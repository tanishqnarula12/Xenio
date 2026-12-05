// Meeting capture: the sound of the meeting, from the one app it runs in (the browser with Google Meet), for XENIO's live
// meeting notes. Only while the user has started it, only that app (other apps' sounds stay out), never XENIO's own voice.
// macOS shows its own screen-and-audio recording indicator the whole time; XENIO shows its own too.
//
// The sound goes to XENIO over a local socket that XENIO opened (in its data folder, readable by the user alone), as one
// JSON line a chunk: {"type": "audio", "session", "seq", "t" (seconds, the Mac's clock), "rate", "pcm" (16-bit mono,
// base64)}; and {"type": "status", ...} lines when something changes. Nothing is written to disk here.
// If XENIO falls behind, chunks are dropped (and said, as a gap) rather than piling up without limit.

import CoreMedia
import Foundation
import ScreenCaptureKit

@available(macOS 13.0, *)
final class MeetingTap: NSObject, SCStreamOutput, SCStreamDelegate {
    static let browsers = ["com.google.Chrome", "com.apple.Safari", "company.thebrowser.Browser", "com.microsoft.edgemac",
                           "com.brave.Browser", "org.mozilla.firefox", "com.google.Chrome.canary", "com.vivaldi.Vivaldi",
                           "com.operasoftware.Opera", "us.zoom.xos", "com.microsoft.teams2"]
    private(set) var session = ""
    private(set) var running = false
    private var stream: SCStream?
    private let queue = DispatchQueue(label: "local.xenio.orb.meeting")
    private let out = DispatchQueue(label: "local.xenio.orb.meeting.out")
    private var socket: Int32 = -1
    private var seq = 0
    private var pending = 0           // chunks handed to the writer and not yet written
    private var dropped = 0
    private let maxPending = 64       // ~6 s of sound: beyond that XENIO is not keeping up, so chunks are dropped and said
    private var rate = 16_000

    /// Starts (or, for the same session, continues: never a second capture) and says where it listens.
    func start(session: String, socketPath: String, appBundle: String?, done: @escaping (String?, String) -> Void) {
        if running && session == self.session {  // the same meeting: never a second capture; only the socket is reconnected
            if socket < 0 && !connect(socketPath, keepCount: true) {
                done("XENIO's meeting socket could not be reached", "")
                return
            }
            status(["state": "capturing", "reconnected": true])
            done(nil, "already capturing")
            return
        }
        stop(reason: "replaced")
        self.session = session
        guard connect(socketPath) else {
            done("XENIO's meeting socket could not be reached", "")
            return
        }
        SCShareableContent.getExcludingDesktopWindows(false, onScreenWindowsOnly: false) { [weak self] content, error in
            guard let self else { return }
            guard let content, let display = content.displays.first else {
                let why = error?.localizedDescription ?? "macOS gave nothing to capture"
                DispatchQueue.main.async { done(why, "") }
                self.status(["state": "error", "error": why])
                return
            }
            let apps = content.applications
            var pick: SCRunningApplication?
            if let wanted = appBundle, !wanted.isEmpty {
                pick = apps.first { $0.bundleIdentifier == wanted }
            } else {  // the browser the user is in, else the first one that is open
                let front = NSWorkspace.shared.frontmostApplication?.bundleIdentifier
                pick = apps.first { $0.bundleIdentifier == front && Self.browsers.contains($0.bundleIdentifier) }
                    ?? Self.browsers.lazy.compactMap { id in apps.first { $0.bundleIdentifier == id } }.first
            }
            guard let app = pick else {
                let why = "no browser with the meeting is open"
                DispatchQueue.main.async { done(why, "") }
                self.status(["state": "error", "error": why])
                return
            }
            let filter = SCContentFilter(display: display, including: [app], exceptingWindows: [])
            let config = SCStreamConfiguration()
            config.capturesAudio = true
            config.excludesCurrentProcessAudio = true
            config.sampleRate = self.rate
            config.channelCount = 1
            config.width = 2
            config.height = 2
            config.minimumFrameInterval = CMTime(value: 1, timescale: 1)
            let made = SCStream(filter: filter, configuration: config, delegate: self)
            do {
                try made.addStreamOutput(self, type: .audio, sampleHandlerQueue: self.queue)
            } catch {
                DispatchQueue.main.async { done(error.localizedDescription, "") }
                return
            }
            made.startCapture { error in
                if error == nil {
                    self.running = true
                    self.status(["state": "capturing", "app": app.applicationName, "bundle": app.bundleIdentifier, "rate": self.rate])
                } else {
                    self.status(["state": "error", "error": error?.localizedDescription ?? "capture did not start"])
                }
                DispatchQueue.main.async { done(error?.localizedDescription, app.applicationName) }
            }
            self.stream = made
        }
    }

    /// Paused: the stream itself stops, so no sound at all is taken until resume.
    func pause() {
        guard running else { return }
        stream?.stopCapture(completionHandler: nil)
        running = false
        status(["state": "paused"])
    }

    func resume(_ done: @escaping (String?) -> Void) {
        guard let stream, !running else { return done(nil) }
        stream.startCapture { [weak self] error in
            if error == nil { self?.running = true; self?.status(["state": "capturing"]) }
            DispatchQueue.main.async { done(error?.localizedDescription) }
        }
    }

    func stop(reason: String = "stopped") {
        stream?.stopCapture(completionHandler: nil)
        stream = nil
        if running || socket >= 0 {
            status(["state": "stopped", "why": reason, "dropped": dropped])
        }
        running = false
        let fd = socket
        socket = -1
        out.async { if fd >= 0 { close(fd) } }
    }

    // MARK: SCStream

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        running = false
        status(["state": "interrupted", "error": error.localizedDescription])
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, buffer.isValid, running else { return }
        var pcm = Data()
        try? buffer.withAudioBufferList { list, _ in
            for audio in list {
                guard let data = audio.mData else { continue }
                let n = Int(audio.mDataByteSize) / MemoryLayout<Float>.size
                let samples = data.assumingMemoryBound(to: Float.self)
                pcm.reserveCapacity(pcm.count + n * 2)
                for i in 0..<n {
                    let v = Int16(max(-1, min(1, samples[i])) * 32767)
                    withUnsafeBytes(of: v.littleEndian) { pcm.append(contentsOf: $0) }
                }
                break  // mono: the first buffer is the sound
            }
        }
        guard !pcm.isEmpty else { return }
        let t = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(buffer))
        seq += 1
        if pending >= maxPending {
            dropped += 1
            if dropped % 10 == 1 { status(["state": "behind", "dropped": dropped, "seq": seq]) }
            return
        }
        pending += 1
        let line: [String: Any] = ["type": "audio", "session": session, "seq": seq, "t": t, "rate": rate,
                                   "pcm": pcm.base64EncodedString()]
        send(line, counted: true)
    }

    // MARK: the socket to XENIO

    private func connect(_ path: String, keepCount: Bool = false) -> Bool {
        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return false }
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(path.utf8)
        guard bytes.count < MemoryLayout.size(ofValue: addr.sun_path) else { close(fd); return false }
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            for (i, b) in bytes.enumerated() { raw[i] = b }
        }
        let ok = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { Darwin.connect(fd, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
        }
        guard ok == 0 else { close(fd); return false }
        var one: Int32 = 1
        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        socket = fd
        if !keepCount {  // a reconnection keeps counting, so XENIO sees exactly what was missed
            seq = 0
            dropped = 0
        }
        pending = 0
        return true
    }

    private func status(_ fields: [String: Any]) {
        var line = fields
        line["type"] = "status"
        line["session"] = session
        send(line, counted: false)
    }

    private func send(_ line: [String: Any], counted: Bool) {
        guard let json = try? JSONSerialization.data(withJSONObject: line) else { return }
        var data = json
        data.append(0x0A)
        out.async { [weak self] in
            guard let self else { return }
            defer { if counted { self.queue.async { self.pending -= 1 } } }
            let fd = self.socket
            guard fd >= 0 else { return }
            data.withUnsafeBytes { raw in
                var offset = 0
                while offset < raw.count {
                    let n = write(fd, raw.baseAddress!.advanced(by: offset), raw.count - offset)
                    if n <= 0 { self.socket = -1; close(fd); return }
                    offset += n
                }
            }
        }
    }
}
