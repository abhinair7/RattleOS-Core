// Turns speech into text with the model that macOS keeps on this computer. Nothing is sent anywhere or written to disk.
// Standard input: one line of JSON {"locale": "en-US", "names": [...]}, then 16 kHz mono 16-bit samples until the end.
// Standard output: a line of JSON for each new reading, {"text": "...", "final": false}, or {"error": "..."}.
import AVFoundation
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

@main struct Hear {
    static func main() async {
        guard #available(macOS 26, *) else { say(["error": "Voice needs macOS 26 or later."]); return }
        do { try await listen() } catch { say(["error": "\(error.localizedDescription)"]) }
    }

    @available(macOS 26, *) static func listen() async throws {
        if CommandLine.arguments.contains("--check") {
            let held = SpeechTranscriber.isAvailable ? await SpeechTranscriber.installedLocales : []
            return say(["locales": held.map { $0.identifier(.bcp47) }.sorted()])
        }
        let asked = try JSONDecoder().decode(Request.self, from: firstLine())
        guard let locale = await SpeechTranscriber.supportedLocale(equivalentTo: Locale(identifier: asked.locale)),
              await SpeechTranscriber.installedLocales.contains(where: { $0.identifier(.bcp47) == locale.identifier(.bcp47) })
        else { return say(["error": "macOS has no speech model for \(asked.locale) yet. Add the language under Keyboard, Dictation in System Settings."]) }
        let ears = SpeechTranscriber(locale: locale, transcriptionOptions: [], reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
        let context = AnalysisContext()
        context.contextualStrings[.general] = asked.names  // So that it expects this company's own names.
        guard let wanted = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [ears]),
              let given = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true),
              let converter = AVAudioConverter(from: given, to: wanted) else { return say(["error": "This computer can't process the sound."]) }
        let (inputs, feed) = AsyncStream.makeStream(of: AnalyzerInput.self)
        let mind = SpeechAnalyzer(inputSequence: inputs, modules: [ears], analysisContext: context)
        let reading = Task {
            var settled = ""
            for try await result in ears.results {
                let text = String(result.text.characters)
                if result.isFinal { settled += text }
                say(["text": (result.isFinal ? settled : settled + text).trimmingCharacters(in: .whitespacesAndNewlines), "final": false])
            }
            return settled
        }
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
        say(["text": try await reading.value.trimmingCharacters(in: .whitespacesAndNewlines), "final": true])
    }
}
