// xenio-hear: XENIO's live ears. Apple's on-device speech recognizer, fed the microphone audio XENIO already has,
// answering with the words while the user is still speaking (Skydive-style: act on what is said as it is said).
//
// stdin, one line each:  S <id>            a new utterance
//                        A <base64 int16>  16 kHz mono PCM for it
//                        E                 the user stopped: finish it
//                        C                 drop it
// stdout, JSON lines:    {"type":"ready","onDevice":true} | {"type":"partial","id":..,"text":..}
//                        {"type":"final","id":..,"text":..} | {"type":"error","error":..}
// `xenio-hear --status [locale]` prints the permission and on-device state and exits.
import AVFoundation
import Foundation
import Speech

setvbuf(stdout, nil, _IOLBF, 0)

func emit(_ body: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: body), let line = String(data: data, encoding: .utf8) else { return }
    print(line)
    fflush(stdout)
}

let args = CommandLine.arguments.dropFirst().filter { !$0.hasPrefix("--") }
let localeID = args.first ?? "en-IN"
guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: localeID)) else {
    emit(["type": "error", "error": "no speech recognizer for \(localeID)"])
    exit(2)
}

func authName(_ status: SFSpeechRecognizerAuthorizationStatus) -> String {
    switch status {
    case .authorized: return "authorized"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "notDetermined"
    @unknown default: return "unknown"
    }
}

if CommandLine.arguments.contains("--status") {
    emit(["type": "status", "auth": authName(SFSpeechRecognizer.authorizationStatus()),
          "onDevice": recognizer.supportsOnDeviceRecognition, "available": recognizer.isAvailable, "locale": localeID])
    exit(0)
}

if CommandLine.arguments.contains("--authorize") {
    // Ask once (run through `open` so macOS shows the prompt for this app), print the answer and exit.
    SFSpeechRecognizer.requestAuthorization { new in
        emit(["type": "status", "auth": authName(new)])
        exit(new == .authorized ? 0 : 3)
    }
    RunLoop.main.run(until: Date().addingTimeInterval(120))
    exit(4)
}

let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false)!
let words = ["XENIO", "Instagram", "YouTube", "WhatsApp", "Safari", "Chrome", "Spotify", "Gmail", "LinkedIn", "Telegram"]
var request: SFSpeechAudioBufferRecognitionRequest?
var task: SFSpeechRecognitionTask?
var current = ""
var finished = Set<String>()

func start(_ id: String) {
    task?.cancel()
    let r = SFSpeechAudioBufferRecognitionRequest()
    r.shouldReportPartialResults = true
    r.requiresOnDeviceRecognition = recognizer.supportsOnDeviceRecognition  // fast, private, no network
    r.contextualStrings = words
    r.taskHint = .dictation
    request = r
    current = id
    task = recognizer.recognitionTask(with: r) { result, error in
        if let result {
            let text = result.bestTranscription.formattedString
            if result.isFinal {
                if !finished.contains(id) { finished.insert(id); emit(["type": "final", "id": id, "text": text]) }
            } else {
                emit(["type": "partial", "id": id, "text": text])
            }
        }
        if let error, !finished.contains(id) {
            finished.insert(id)
            emit(["type": "final", "id": id, "text": "", "error": error.localizedDescription])
        }
    }
}

func feed(_ b64: Substring) {
    guard let r = request, let data = Data(base64Encoded: String(b64)), data.count >= 2 else { return }
    let count = data.count / 2
    guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count)) else { return }
    buffer.frameLength = AVAudioFrameCount(count)
    let out = buffer.floatChannelData![0]
    data.withUnsafeBytes { raw in
        let samples = raw.bindMemory(to: Int16.self)
        for i in 0..<count { out[i] = Float(samples[i]) / 32768.0 }
    }
    r.append(buffer)
}

func begin() {
    let status = SFSpeechRecognizer.authorizationStatus()
    guard status == .authorized else {
        if status == .notDetermined {
            SFSpeechRecognizer.requestAuthorization { new in
                DispatchQueue.main.async {
                    if new == .authorized { begin() } else { emit(["type": "error", "error": "speech recognition: \(authName(new))"]); exit(3) }
                }
            }
        } else {
            emit(["type": "error", "error": "speech recognition: \(authName(status))"])
            exit(3)
        }
        return
    }
    emit(["type": "ready", "onDevice": recognizer.supportsOnDeviceRecognition, "locale": localeID])
    Thread.detachNewThread {
        while let line = readLine(strippingNewline: true) {
            DispatchQueue.main.async {
                if line.hasPrefix("A ") { feed(line.dropFirst(2)) }
                else if line.hasPrefix("S ") { start(String(line.dropFirst(2))) }
                else if line == "E" { request?.endAudio() }
                else if line == "C" { task?.cancel(); request = nil }
            }
        }
        DispatchQueue.main.async { exit(0) }
    }
}

begin()
RunLoop.main.run()
