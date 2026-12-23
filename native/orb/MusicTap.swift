// Music mode: the orb moves with what the Mac is playing. macOS's own system-audio capture (ScreenCaptureKit) hands over
// the sound; only its loudness and its beats are measured, here, and sent to the orb. Nothing is recorded, kept or sent
// anywhere, and it runs only while the person has music mode on, or while Home is on screen and a song is playing. It needs
// the Screen & System Audio Recording permission, the same one XENIO asks for to look at the screen.

import CoreMedia
import Foundation
import ScreenCaptureKit

@available(macOS 13.0, *)
final class MusicTap: NSObject, SCStreamOutput, SCStreamDelegate {
    /// on the main queue, about 30 times a second
    var onLevel: ((Heard) -> Void)?
    var onStop: ((String) -> Void)?
    private var stream: SCStream?
    private let queue = DispatchQueue(label: "local.xenio.orb.music")
    private var ear = BeatEar()
    private var lastSent: CFTimeInterval = 0

    func start(_ done: @escaping (String?) -> Void) {
        SCShareableContent.getExcludingDesktopWindows(false, onScreenWindowsOnly: true) { [weak self] content, error in
            guard let self else { return }
            guard let display = content?.displays.first else {
                DispatchQueue.main.async { done(error?.localizedDescription ?? "macOS gave no screen to listen through") }
                return
            }
            let filter = SCContentFilter(display: display, excludingWindows: [])
            let config = SCStreamConfiguration()
            config.capturesAudio = true
            config.excludesCurrentProcessAudio = true  // never XENIO's own voice
            config.sampleRate = 48_000
            config.channelCount = 2
            config.width = 2  // the picture is not wanted: the smallest there is, once a second
            config.height = 2
            config.minimumFrameInterval = CMTime(value: 1, timescale: 1)
            let made = SCStream(filter: filter, configuration: config, delegate: self)
            do {
                try made.addStreamOutput(self, type: .audio, sampleHandlerQueue: self.queue)
            } catch {
                DispatchQueue.main.async { done(error.localizedDescription) }
                return
            }
            made.startCapture { error in
                DispatchQueue.main.async { done(error?.localizedDescription) }
            }
            self.stream = made
        }
    }

    func stop() {
        stream?.stopCapture(completionHandler: nil)
        stream = nil
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        DispatchQueue.main.async { [weak self] in self?.onStop?(error.localizedDescription) }
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, buffer.isValid else { return }
        var mono: [Float] = []
        try? buffer.withAudioBufferList { list, _ in
            for audio in list {
                guard let data = audio.mData else { continue }
                let n = Int(audio.mDataByteSize) / MemoryLayout<Float>.size
                let samples = data.assumingMemoryBound(to: Float.self)
                if mono.count < n { mono += [Float](repeating: 0, count: n - mono.count) }
                for i in 0..<n { mono[i] += samples[i] * 0.5 }
            }
        }
        guard !mono.isEmpty else { return }
        let heard = ear.hear(mono)
        let now = CACurrentMediaTime()
        guard heard.beat || now - lastSent > 1.0 / 32 else { return }
        lastSent = now
        DispatchQueue.main.async { [weak self] in self?.onLevel?(heard) }
    }
}

/// What a moment of music is like. All 0...1.
struct Heard {
    var level = 0.0   // loudness
    var bass = 0.0
    var pump = 0.0    // the bass against this song's own loudest bass: it falls between two kicks, however loud the song is
    var beat = false
    var bands = [Double](repeating: 0, count: BeatEar.bandCount)  // low notes to high, each against its own loudest
}

/// Measures the sound as it comes. A beat is a kick that rises out of the bass that was there: a song mastered loud has as
/// much bass between the beats as on them, so it is the rise that counts, not the loudness.
struct BeatEar {
    static let bandCount = 16
    private struct Band {
        var b0 = 0.0, a1 = 0.0, a2 = 0.0  // a band-pass: b1 is 0 and b2 is -b0
        var x1 = 0.0, x2 = 0.0, y1 = 0.0, y2 = 0.0
        var peak = 0.0
    }
    private let rate: Double
    private var bands: [Band] = []
    private var low1 = 0.0, low2 = 0.0
    private var peak = 0.0, slow = 0.0, clock = 0.0, lastBeat = -1.0
    private var armed = true

    init(rate: Double = 48_000) {
        self.rate = rate
        for i in 0..<Self.bandCount {
            let hz = 55 * pow(11_000 / 55, Double(i) / Double(Self.bandCount - 1))
            let w = 2 * Double.pi * hz / rate, alpha = sin(w) / (2 * 2.4), a0 = 1 + alpha
            var band = Band()
            band.b0 = alpha / a0
            band.a1 = -2 * cos(w) / a0
            band.a2 = (1 - alpha) / a0
            bands.append(band)
        }
    }

    mutating func hear(_ mono: [Float]) -> Heard {
        let n = Double(mono.count), dt = n / rate
        clock += dt
        var out = Heard(), sum = 0.0, bassSum = 0.0
        for v in mono {
            let x = Double(v)
            sum += x * x
            low1 += 0.014 * (x - low1)  // twice over: below about 100 Hz, where the kick drum is
            low2 += 0.014 * (low1 - low2)
            bassSum += low2 * low2
        }
        let rms = (sum / n).squareRoot(), bass = (bassSum / n).squareRoot()
        out.level = min(1, max(0, (20 * log10(rms + 1e-9) + 48) / 42))  // -48 dB and below is silence, -6 dB is full
        out.bass = min(1, max(0, (20 * log10(bass + 1e-9) + 54) / 44))
        peak = max(bass, peak * exp(-dt / 5), 0.004)
        out.pump = min(1, bass / peak)
        let rise = out.pump - slow
        slow += rise * (1 - exp(-dt / (rise > 0 ? 0.16 : 0.09)))
        if rise < 0.06 { armed = true }
        if armed && rise > 0.2 && out.bass > 0.2 && clock - lastBeat > 0.2 {
            armed = false
            lastBeat = clock
            out.beat = true
        }
        for i in bands.indices {
            var band = bands[i], energy = 0.0
            for v in mono {
                let x = Double(v)
                let y = band.b0 * (x - band.x2) - band.a1 * band.y1 - band.a2 * band.y2
                band.x2 = band.x1; band.x1 = x
                band.y2 = band.y1; band.y1 = y
                energy += y * y
            }
            let loud = (energy / n).squareRoot()
            band.peak = max(loud, band.peak * exp(-dt / 4), rms * 0.02, 0.0008)
            out.bands[i] = pow(min(1, loud / band.peak), 1.4)
            bands[i] = band
        }
        return out
    }
}

/// 120 beats a minute under a loud, steady sound, as a song mastered loud is; a steady hum; silence.
func beatSelfTest() -> [String] {
    func beats(seconds: Double, _ sound: (Double) -> Double) -> (times: [Double], pump: [Double], bands: [Double]) {
        var ear = BeatEar(), times: [Double] = [], pump: [Double] = [], top = [Double](repeating: 0, count: BeatEar.bandCount)
        let chunk = 960
        for c in 0..<Int(seconds * 48_000) / chunk {
            let mono = (0..<chunk).map { Float(sound(Double(c * chunk + $0) / 48_000)) }
            let heard = ear.hear(mono), t = Double(c * chunk) / 48_000
            if heard.beat { times.append(t) }
            if t > 2 { pump.append(heard.pump); for i in top.indices { top[i] = max(top[i], heard.bands[i]) } }
        }
        return (times, pump, top)
    }
    var wrong: [String] = []
    let song = beats(seconds: 10) { t in
        let since = t.truncatingRemainder(dividingBy: 0.5)
        return 0.5 * exp(-since * 14) * sin(2 * .pi * 55 * since) + 0.14 * sin(2 * .pi * 82 * t) + 0.12 * sin(2 * .pi * 440 * t) + 0.08 * sin(2 * .pi * 3000 * t)
    }
    if !(18...21).contains(song.times.count) { wrong.append("beats: 20 kicks were heard as \(song.times.count)") }
    let late = song.times.map { min($0.truncatingRemainder(dividingBy: 0.5), 0.5 - $0.truncatingRemainder(dividingBy: 0.5)) }.max() ?? 1
    if late > 0.06 { wrong.append("beats: a beat came \(late) s off its kick") }
    if (song.pump.max() ?? 0) - (song.pump.min() ?? 1) < 0.4 { wrong.append("beats: the bass hardly moves between kicks") }
    if song.bands.max() ?? 0 < 0.9 { wrong.append("beats: no band moves") }
    let hum = beats(seconds: 8) { 0.3 * sin(2 * .pi * 60 * $0) }
    if hum.times.filter({ $0 > 1 }).count > 0 { wrong.append("beats: a steady hum was taken for beats") }
    if !beats(seconds: 4, { _ in 0 }).times.isEmpty { wrong.append("beats: silence was taken for beats") }
    return wrong
}
