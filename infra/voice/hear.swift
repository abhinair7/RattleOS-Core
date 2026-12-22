// Turns speech into text with the model that macOS keeps on this computer. Nothing is sent anywhere or written to disk.
// Standard input: one line of JSON {"locale": "en-US", "names": [...]}, then 16 kHz mono 16-bit samples until the end.
// Standard output: a line of JSON for each new reading, {"text": "...", "final": false}, or {"error": "..."}.
@preconcurrency import AVFoundation
import Foundation
import Speech

struct Request: Decodable { let locale: String; let names: [String] }

func say(_ what: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: what) else { return }
    FileHandle.standardOutput.write(data + Data([10]))
}

func firstLine() -> Data {
    var line = Data(), byte = UInt8(0)
    while line.count < 1_000_000, read(0, &byte, 1) == 1, byte != 10 { line.append(byte) }
    return line
}

@available(macOS 26, *)
struct Transcript: Sendable {
    var settled = ""
    var segments = [[[String: String]]]()

    mutating func add(_ best: AttributedString, _ alternatives: [AttributedString], _ final: Bool) {
        let text = String(best.characters)
        say(["text": (settled + text).trimmingCharacters(in: .whitespacesAndNewlines), "final": false])
        guard final else { return }
        settled += text
        // Keep alternatives within their audio segment. Never mix words from different readings.
        let choices = [best] + alternatives.prefix(5)
        segments.append(choices.map { choice in
            var row = ["text": String(choice.characters)]
            if let confidence = choice.runs.compactMap({ $0.transcriptionConfidence }).min() {
                row["confidence"] = String(confidence)
            }
            return row
        })
    }
}

@main struct Hear {
    static func main() async {
        guard #available(macOS 26, *) else { say(["error": "Voice needs macOS 26 or later."]); return }
        do { try await listen() } catch { say(["error": "\(error.localizedDescription)"]) }
    }

    @available(macOS 26, *) static func listen() async throws {
        // The switches allow paired offline measurements on the same PCM.
        let dictation = CommandLine.arguments.contains("--dictation")
        let plain = CommandLine.arguments.contains("--plain")
        let installed = dictation ? await DictationTranscriber.installedLocales :
            (SpeechTranscriber.isAvailable ? await SpeechTranscriber.installedLocales : [])
        if CommandLine.arguments.contains("--check") {
            return say(["locales": installed.map { $0.identifier(.bcp47) }.sorted()])
        }
        let asked = try JSONDecoder().decode(Request.self, from: firstLine())
        let requested = Locale(identifier: asked.locale)
        guard let locale = installed.first(where: { $0.identifier(.bcp47) == requested.identifier(.bcp47) })
        else { return say(["error": "macOS has no speech model for this language. Check Dictation in System Settings."]) }

        let ears: any SpeechModule
        if dictation {
            ears = DictationTranscriber(locale: locale, contentHints: [], transcriptionOptions: [],
                reportingOptions: [.volatileResults, .alternativeTranscriptions], attributeOptions: [.transcriptionConfidence])
        } else {
            ears = SpeechTranscriber(locale: locale, transcriptionOptions: [],
                reportingOptions: plain ? [.volatileResults, .fastResults] : [.volatileResults, .fastResults, .alternativeTranscriptions],
                attributeOptions: plain ? [] : [.transcriptionConfidence])
        }
        guard let wanted = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [ears]),
              let given = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: given, to: wanted) else { return say(["error": "This computer can't process the sound."]) }
        let (inputs, feed) = AsyncStream.makeStream(of: AnalyzerInput.self)
        let mind = SpeechAnalyzer(modules: [ears])
        let context = AnalysisContext()
        context.contextualStrings[.general] = asked.names
        try await mind.setContext(context)
        if !CommandLine.arguments.contains("--cold") {
            try await mind.prepareToAnalyze(in: wanted)
        }
        // Blocking reads on stdin must never prevent a partial result reaching the page.
        let reading = Task.detached {
            var transcript = Transcript()
            if let speech = ears as? SpeechTranscriber {
                for try await result in speech.results {
                    transcript.add(result.text, result.alternatives, result.isFinal)
                }
            } else if let speech = ears as? DictationTranscriber {
                for try await result in speech.results {
                    transcript.add(result.text, result.alternatives, result.isFinal)
                }
            }
            return transcript
        }
        try await mind.start(inputSequence: inputs)
        var left = Data()
        while true {
            let chunk = FileHandle.standardInput.availableData
            if chunk.isEmpty { break }
            left.append(chunk)
            let frames = left.count / 2
            guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat: given, frameCapacity: AVAudioFrameCount(frames)) else { continue }
            left.copyBytes(to: UnsafeMutableRawBufferPointer(start: buffer.int16ChannelData![0], count: frames * 2), count: frames * 2)
            buffer.frameLength = AVAudioFrameCount(frames)
            left = Data(left.dropFirst(frames * 2))
            let room = AVAudioFrameCount(Double(frames) * wanted.sampleRate / given.sampleRate) + 64
            guard let out = AVAudioPCMBuffer(pcmFormat: wanted, frameCapacity: room) else { continue }
            var used = false
            converter.convert(to: out, error: nil) { _, status in
                status.pointee = used ? .noDataNow : .haveData
                defer { used = true }
                return used ? nil : buffer
            }
            if out.frameLength > 0 { feed.yield(AnalyzerInput(buffer: out)) }
        }
        feed.finish()
        try await mind.finalizeAndFinishThroughEndOfInput()
        let transcript = try await reading.value
        say(["text": transcript.settled.trimmingCharacters(in: .whitespacesAndNewlines),
             "segments": transcript.segments, "final": true])
    }
}
