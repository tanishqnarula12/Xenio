// XENIO Live: this Mac's main screen as H.264 video on standard output, for the phone you allowed (app/ui/remote.py).
// Nothing is written to disk. It ends when its output closes or its input does (XENIO went away), and macOS shows its own
// screen-sharing mark while it runs.
//
// Out: records of  [1 byte kind][4 bytes length][data], kind 0 = settings (JSON), 1 = a picture that stands alone, 2 = a change.
// A picture's data starts with 4 bytes: when it was taken, in milliseconds since the start.
// In:  one line at a time:  "key" = send a whole picture now,  "bits N" = aim for N bits a second.
import CoreMedia
import Foundation
import ScreenCaptureKit
import VideoToolbox

setvbuf(stdout, nil, _IONBF, 0)
signal(SIGPIPE, SIG_IGN)
func fail(_ why: String) -> Never { FileHandle.standardError.write(Data((why + "\n").utf8)); exit(1) }

let args = CommandLine.arguments
let maxEdge = args.count > 1 ? Int(args[1]) ?? 1600 : 1600
let fps = args.count > 2 ? Int(args[2]) ?? 30 : 30

final class Live: NSObject, SCStreamOutput, SCStreamDelegate {
    let queue = DispatchQueue(label: "xenio.live", qos: .userInteractive)
    var stream: SCStream?, encoder: VTCompressionSession?
    var width = 0, height = 0, wantKey = true, told = Data(), begun = CFAbsoluteTimeGetCurrent(), last: CVPixelBuffer?, lastAt = CFAbsoluteTime(0)

    func start() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) ?? content.displays.first else { fail("no display") }
        let native = CGDisplayCopyDisplayMode(display.displayID).map { ($0.pixelWidth, $0.pixelHeight) } ?? (display.width, display.height)
        let scale = min(1, Double(maxEdge) / Double(max(native.0, native.1)))
        width = Int(Double(native.0) * scale) / 2 * 2; height = Int(Double(native.1) * scale) / 2 * 2
        let c = SCStreamConfiguration()
        c.width = width; c.height = height; c.showsCursor = true; c.queueDepth = 4
        c.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange
        c.minimumFrameInterval = CMTime(value: 1, timescale: CMTimeScale(fps))
        try makeEncoder()
        let s = SCStream(filter: SCContentFilter(display: display, excludingWindows: []), configuration: c, delegate: self)
        try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        stream = s
        try await s.startCapture()
    }

    func makeEncoder() throws {
        var e: VTCompressionSession?
        let spec = [kVTVideoEncoderSpecification_EnableLowLatencyRateControl: true] as CFDictionary
        guard VTCompressionSessionCreate(allocator: nil, width: Int32(width), height: Int32(height), codecType: kCMVideoCodecType_H264, encoderSpecification: spec,
                                         imageBufferAttributes: nil, compressedDataAllocator: nil, outputCallback: nil, refcon: nil, compressionSessionOut: &e) == noErr, let e else { fail("no video encoder") }
        func set(_ k: CFString, _ v: Any) { VTSessionSetProperty(e, key: k, value: v as CFTypeRef) }
        set(kVTCompressionPropertyKey_RealTime, true)
        set(kVTCompressionPropertyKey_AllowFrameReordering, false)
        set(kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_High_AutoLevel)
        set(kVTCompressionPropertyKey_ExpectedFrameRate, fps)
        set(kVTCompressionPropertyKey_MaxKeyFrameInterval, 100_000) // whole pictures only when asked for: they are the heavy ones
        set(kVTCompressionPropertyKey_AverageBitRate, 4_000_000)
        encoder = e
    }

    func stream(_ s: SCStream, didOutputSampleBuffer b: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, let image = b.imageBuffer, // a screen that did not change sends no picture
              let info = (CMSampleBufferGetSampleAttachmentsArray(b, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]])?.first,
              let raw = info[.status] as? Int, SCFrameStatus(rawValue: raw) == .complete else { return }
        last = image
        encode(image)
    }

    func encode(_ image: CVPixelBuffer) {
        guard let encoder else { return }
        lastAt = max(CFAbsoluteTimeGetCurrent(), lastAt + 0.001)
        let props = wantKey ? [kVTEncodeFrameOptionKey_ForceKeyFrame: true] as CFDictionary : nil
        wantKey = false
        let at = CMTime(value: CMTimeValue((lastAt - begun) * 1000), timescale: 1000)
        VTCompressionSessionEncodeFrame(encoder, imageBuffer: image, presentationTimeStamp: at, duration: .invalid, frameProperties: props, infoFlagsOut: nil) { [self] status, _, out in
            guard status == noErr, let out, CMSampleBufferDataIsReady(out) else { return }
            queue.async { self.send(out) }
        }
    }

    func send(_ b: CMSampleBuffer) {
        let first = (CMSampleBufferGetSampleAttachmentsArray(b, createIfNecessary: false) as? [[CFString: Any]])?.first
        let key = !(first?[kCMSampleAttachmentKey_NotSync] as? Bool ?? false)
        if key, let f = CMSampleBufferGetFormatDescription(b),
           let atoms = CMFormatDescriptionGetExtension(f, extensionKey: kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms) as? [String: Any],
           let avcc = atoms["avcC"] as? Data, avcc.count > 3 {
            let codec = String(format: "avc1.%02x%02x%02x", avcc[1], avcc[2], avcc[3])
            let head = try! JSONSerialization.data(withJSONObject: ["codec": codec, "width": width, "height": height, "avcc": avcc.base64EncodedString()], options: .sortedKeys)
            if head != told { told = head; write(0, head) }
        }
        guard let block = CMSampleBufferGetDataBuffer(b) else { return }
        let size = CMBlockBufferGetDataLength(block)
        var data = Data(count: size + 4)
        let taken = UInt32(truncatingIfNeeded: CMSampleBufferGetPresentationTimeStamp(b).value).bigEndian
        data.withUnsafeMutableBytes {
            $0.storeBytes(of: taken, as: UInt32.self)
            _ = CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: size, destination: $0.baseAddress! + 4)
        }
        write(key ? 1 : 2, data)
    }

    func write(_ kind: UInt8, _ data: Data) {
        var record = Data([kind])
        withUnsafeBytes(of: UInt32(data.count).bigEndian) { record.append(contentsOf: $0) }
        record.append(data)
        record.withUnsafeBytes { p in
            var off = 0
            while off < p.count {
                let n = Darwin.write(1, p.baseAddress! + off, p.count - off)
                if n <= 0 { if n < 0 && errno == EINTR { continue }; exit(0) }
                off += n
            }
        }
    }

    func order(_ line: String) {
        queue.async { [self] in
            if line == "key" { wantKey = true; if let last { encode(last) } }
            else if line.hasPrefix("bits "), let n = Int(line.dropFirst(5)), let encoder { VTSessionSetProperty(encoder, key: kVTCompressionPropertyKey_AverageBitRate, value: n as CFNumber) }
        }
    }
    func stream(_ s: SCStream, didStopWithError e: Error) { fail("stopped: \(e.localizedDescription)") }
}

let live = Live()
Task { do { try await live.start() } catch { fail(error.localizedDescription) } }
Thread.detachNewThread { while let line = readLine() { live.order(line) }; exit(0) }
dispatchMain()
