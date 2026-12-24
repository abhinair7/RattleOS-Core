// Reads a sound or video file on this computer. Nothing is sent anywhere or written to disk.
//   listen about FILE               {"seconds": 61.5, "sound": true, "wide": 1920, "high": 1080, "languages": ["en-US", ...]}
//   listen speech FILE LANGUAGE     a line for each phrase: {"from": 1.2, "to": 4.0, "text": "...", "words": [[start, end, from, to], ...]}
//   listen screen FILE              a line for each new picture that a video shows: {"at": 12.0, "text": "...", "looks": [["blackboard", 0.93], ...]}
//   listen frame FILE SECOND WIDTH  {"image": "base64 JPEG"}
//   listen loud FILE COUNT          {"loud": [0.0 to 1.0, ...]}, so that the page can draw the sound
// The words come from the model that macOS keeps on this computer for dictation, so speech needs macOS 26 or later.
@preconcurrency import AVFoundation
import AppKit
import Speech
import Vision

func say(_ what: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: what) else { return }
    FileHandle.standardOutput.write(data + Data([10]))
}

func stop(_ why: String) -> Never { say(["error": why]); exit(1) }

/// Two digits, which JSON would otherwise write as 0.29999999999999999.
func two(_ v: Double) -> NSDecimalNumber { NSDecimalNumber(string: String(format: "%.2f", v.isFinite ? v : 0)) }

/// The sound of a file as plain numbers, piece by piece, as fast as somebody takes them.
struct Pieces: AsyncSequence, AsyncIteratorProtocol {
    typealias Element = CMSampleBuffer
    let reader: AVAssetReader, output: AVAssetReaderTrackOutput

    init?(_ asset: AVAsset, _ track: AVAssetTrack, _ rate: Double, whole: Bool) throws {
        reader = try AVAssetReader(asset: asset)
        output = AVAssetReaderTrackOutput(track: track, outputSettings: [
            AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: rate, AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: whole ? 16 : 32,
            AVLinearPCMIsFloatKey: !whole, AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false,
        ])
        output.alwaysCopiesSampleData = false
        guard reader.canAdd(output) else { return nil }
        reader.add(output)
        guard reader.startReading() else { return nil }
    }

    func makeAsyncIterator() -> Pieces { self }
    mutating func next() async -> CMSampleBuffer? { output.copyNextSampleBuffer() }
}

/// What a sample holds, copied into a buffer that the recognizer takes.
func buffer(_ sample: CMSampleBuffer, _ format: AVAudioFormat) -> AVAudioPCMBuffer? {
    let count = AVAudioFrameCount(CMSampleBufferGetNumSamples(sample))
    guard count > 0, let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: count) else { return nil }
    out.frameLength = count
    let done = CMSampleBufferCopyPCMDataIntoAudioBufferList(sample, at: 0, frameCount: Int32(count), into: out.mutableAudioBufferList)
    return done == noErr ? out : nil
}

@available(macOS 26, *)
struct Inputs: AsyncSequence, AsyncIteratorProtocol, @unchecked Sendable {
    typealias Element = AnalyzerInput
    var pieces: Pieces
    let format: AVAudioFormat

    func makeAsyncIterator() -> Inputs { self }
    mutating func next() async -> AnalyzerInput? {
        while let sample = await pieces.next() {
            if let made = buffer(sample, format) { return AnalyzerInput(buffer: made) }
        }
        return nil
    }
}

@available(macOS 26, *)
func languages() async -> [String] {
    SpeechTranscriber.isAvailable ? await SpeechTranscriber.installedLocales.map { $0.identifier(.bcp47) }.sorted() : []
}

@available(macOS 26, *)
func speech(_ asset: AVAsset, _ track: AVAssetTrack, _ language: String) async throws {
    let here = SpeechTranscriber.isAvailable ? await SpeechTranscriber.installedLocales : []
    let wanted = Locale(identifier: language)
    guard let locale = here.first(where: { $0.identifier(.bcp47) == wanted.identifier(.bcp47) }) ?? here.first(where: { $0.language.languageCode == wanted.language.languageCode })
    else { stop("macOS has no speech model for this language on this computer. Turn on Dictation for it in System Settings.") }
    let ears = SpeechTranscriber(locale: locale, transcriptionOptions: [], reportingOptions: [], attributeOptions: [.audioTimeRange])
    guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [ears]),
          let pieces = try Pieces(asset, track, format.sampleRate, whole: format.commonFormat == .pcmFormatInt16) else { stop("The sound in this file can't be read.") }
    let mind = SpeechAnalyzer(modules: [ears])
    let told = Task {
        for try await result in ears.results {
            var words = [[Any]](), at = 0
            for run in result.text.runs {
                let long = result.text[run.range].unicodeScalars.count
                if let time = run.audioTimeRange { words.append([at, at + long, two(time.start.seconds), two(time.end.seconds)]) }
                at += long
            }
            say(["from": two(result.range.start.seconds), "to": two(result.range.end.seconds), "text": String(result.text.characters), "words": words])
        }
    }
    let last = try await mind.analyzeSequence(Inputs(pieces: pieces, format: format))
    if let last { try await mind.finalizeAndFinish(through: last) } else { await mind.cancelAndFinishNow() }
    try await told.value
}

/// How loud each of `count` equal stretches is, as the ear hears it: half as loud is about 10 decibels less.
func loud(_ asset: AVAsset, _ track: AVAssetTrack, _ seconds: Double, _ count: Int) async throws {
    let rate = 8000.0
    guard var pieces = try Pieces(asset, track, rate, whole: true) else { stop("The sound in this file can't be read.") }
    var sums = [Double](repeating: 0, count: count), many = [Double](repeating: 0, count: count), at = 0
    let each = Swift.max(1, seconds * rate / Double(count))
    while let sample = await pieces.next() {
        guard let block = CMSampleBufferGetDataBuffer(sample) else { continue }
        var length = 0, start: UnsafeMutablePointer<CChar>?
        guard CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &length, dataPointerOut: &start) == noErr, let start else { continue }
        start.withMemoryRebound(to: Int16.self, capacity: length / 2) { numbers in
            for i in 0..<length / 2 {
                let place = Swift.min(count - 1, Int(Double(at) / each)), v = Double(numbers[i]) / 32768
                sums[place] += v * v
                many[place] += 1
                at += 1
            }
        }
    }
    let level = zip(sums, many).map { $1 > 0 ? 10 * log10($0 / $1 + 1e-9) : -90 }
    let top = Swift.max(-50, level.max() ?? -50)
    say(["loud": level.map { two(pow(2, Swift.max(-60, $0 - top) / 10)) }])
}

func still(_ asset: AVAsset, _ wide: CGFloat, _ slack: Double) -> AVAssetImageGenerator {
    let made = AVAssetImageGenerator(asset: asset)
    made.appliesPreferredTrackTransform = true
    made.maximumSize = CGSize(width: wide, height: wide)
    made.requestedTimeToleranceBefore = CMTime(seconds: slack, preferredTimescale: 600)
    made.requestedTimeToleranceAfter = CMTime(seconds: slack, preferredTimescale: 600)
    return made
}

/// 64 by 36 greys, enough to see whether a video shows something new: another slide changes about one in twenty of them.
func greys(_ image: CGImage) -> [Int] {
    var out = [UInt8](repeating: 0, count: 2304)
    out.withUnsafeMutableBytes { place in
        guard let canvas = CGContext(data: place.baseAddress, width: 64, height: 36, bitsPerComponent: 8, bytesPerRow: 64, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return }
        canvas.interpolationQuality = .medium
        canvas.draw(image, in: CGRect(x: 0, y: 0, width: 64, height: 36))
    }
    return out.map(Int.init)
}

/// The words in a picture, line by line, and what macOS says it shows. It gives a name only where 9 of 10 such names are right.
func seen(_ image: CGImage) -> (String, [[Any]]) {
    let words = VNRecognizeTextRequest(), looks = VNClassifyImageRequest()
    words.recognitionLevel = .accurate
    words.usesLanguageCorrection = false
    try? VNImageRequestHandler(cgImage: image).perform([words, looks])
    let lines = (words.results ?? []).filter { $0.confidence > 0.4 }.sorted { $0.boundingBox.midY > $1.boundingBox.midY }.compactMap { $0.topCandidates(1).first?.string }
    let names = (looks.results ?? []).filter { $0.hasMinimumRecall(0.01, forPrecision: 0.9) }.prefix(8).map { [$0.identifier.replacingOccurrences(of: "_", with: " "), two(Double($0.confidence))] as [Any] }
    return (lines.joined(separator: "\n"), Array(names))
}

/// Looks every two seconds, and reads only what changed.
func screen(_ asset: AVAsset, _ seconds: Double) async {
    let small = still(asset, 160, 1), large = still(asset, 1600, 0.5)
    var last = [Int](), text = "", names = "", at = 0.0, kept = 0
    let step = Swift.max(2, seconds / 3600)
    while at < seconds, kept < 600 {
        defer { at += step }
        let moment = CMTime(seconds: at, preferredTimescale: 600)
        guard let image = try? await small.image(at: moment).image else { continue }
        let now = greys(image)
        guard last.isEmpty || zip(now, last).filter({ abs($0 - $1) > 20 }).count > 23, let whole = try? await large.image(at: moment).image else { continue }
        last = now
        let (words, looks) = seen(whole), called = looks.map { "\($0[0])" }.joined(separator: ",")
        if words != text || called != names { say(["at": two(at), "text": words == text ? "" : words, "looks": looks]); kept += 1 }
        (text, names) = (words, called)
    }
}

@main struct Listen {
    static func main() async {
        let words = CommandLine.arguments
        guard words.count >= 3, FileManager.default.isReadableFile(atPath: words[2]) else { stop("The file can't be opened.") }
        let asset = AVURLAsset(url: URL(fileURLWithPath: words[2]), options: [AVURLAssetPreferPreciseDurationAndTimingKey: true])
        do { try await go(words, asset) } catch { stop("This recording can't be read. It may be damaged, or in a format that macOS doesn't know.") }
    }

    static func go(_ words: [String], _ asset: AVURLAsset) async throws {
        let seconds = try await asset.load(.duration).seconds
        let sound = try await asset.loadTracks(withMediaType: .audio).first, picture = try await asset.loadTracks(withMediaType: .video).first
        guard seconds.isFinite, seconds > 0, sound != nil || picture != nil else { stop("There is no sound and no picture in this file.") }
        let more = words.count > 3 ? words[3] : ""
        switch words[1] {
        case "about":
            var size = CGSize.zero
            if let picture { let (natural, turn) = try await picture.load(.naturalSize, .preferredTransform); size = natural.applying(turn) }
            var known = [String]()
            if #available(macOS 26, *) { known = await languages() }
            var made = ""
            if let item = try? await asset.load(.creationDate), let day = try? await item.load(.dateValue) { made = String(ISO8601DateFormatter.string(from: day, timeZone: .current, formatOptions: .withFullDate)) }
            say(["seconds": two(seconds), "made": made, "sound": sound != nil, "wide": Int(abs(size.width)), "high": Int(abs(size.height)), "languages": known])
        case "speech":
            guard let sound else { return }
            guard #available(macOS 26, *) else { stop("Hearing a recording needs macOS 26 or later.") }
            try await speech(asset, sound, more)
        case "screen":
            if picture != nil { await screen(asset, seconds) }
        case "frame":
            guard picture != nil, let second = Double(more), words.count > 4, let wide = Double(words[4]), (16...4000).contains(wide) else { stop("There is no such picture.") }
            let image = try await still(asset, wide, 0.1).image(at: CMTime(seconds: Swift.min(Swift.max(0, second), Swift.max(0, seconds - 0.05)), preferredTimescale: 600)).image
            guard let data = NSBitmapImageRep(cgImage: image).representation(using: .jpeg, properties: [.compressionFactor: 0.8]) else { stop("There is no such picture.") }
            say(["image": data.base64EncodedString()])
        case "loud":
            guard let sound, let count = Int(more), (1...4000).contains(count) else { stop("There is no sound in this file.") }
            try await loud(asset, sound, seconds, count)
        default: stop("Unknown command.")
        }
    }
}
