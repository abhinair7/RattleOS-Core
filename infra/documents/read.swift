// Reads a PDF or a picture on this computer. Nothing is sent anywhere or written to disk.
//   read text FILE                   a line of JSON for each page: {"page": 1, "text": "...", "places": [...]}. A picture also says what it
//                                    shows, the day it was taken, and comes once more in small: {"looks": [...], "made": "...", "small": "..."}
//   read page FILE PAGE START END    one line, {"image": "base64 JPEG"}, with those characters of the page's text marked
//   read page FILE PAGE PLACES       the same, with these places marked: [[x, y, width, height], ...]
// A page without text of its own is a scan, so its words are recognized from its picture. Only then there are places, one for
// each piece of text: [start, end, x, y, width, height], as characters of the text and shares of the page from its lower left.
import AppKit
import PDFKit
import Vision

let most = 2000

func say(_ what: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: what) else { return }
    FileHandle.standardOutput.write(data + Data([10]))
}

func stop(_ why: String) -> Never { say(["error": why]); exit(1) }

/// The page as a picture, upright, on white.
func picture(_ page: PDFPage, width: CGFloat) -> CGImage? {
    let box = page.bounds(for: .cropBox), turned = page.rotation % 180 != 0
    let size = turned ? CGSize(width: box.height, height: box.width) : box.size
    guard size.width.isFinite, size.height.isFinite, size.width > 1, size.height > 1 else { return nil }
    let scale = min(width / size.width, 6000 / size.height)
    guard let canvas = CGContext(data: nil, width: Int(size.width * scale), height: Int(size.height * scale), bitsPerComponent: 8, bytesPerRow: 0,
                                 space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
    canvas.setFillColor(CGColor(gray: 1, alpha: 1))
    canvas.fill(CGRect(x: 0, y: 0, width: canvas.width, height: canvas.height))
    canvas.scaleBy(x: scale, y: scale)
    page.draw(with: .cropBox, to: canvas)
    return canvas.makeImage()
}

/// The lines in a picture, top to bottom, each with its place as shares of the picture.
func lines(_ image: CGImage) -> [[(String, CGRect)]] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false  // It would turn part numbers into words.
    try? VNImageRequestHandler(cgImage: image).perform([request])
    let found = (request.results ?? []).compactMap { seen in seen.topCandidates(1).first.map { ($0.string, seen.boundingBox) } }
    // Pieces at the same height are cells of one row.
    var rows = [[(String, CGRect)]]()
    for piece in found.sorted(by: { $0.1.midY > $1.1.midY }) {
        if let first = rows.last?.first, abs(first.1.midY - piece.1.midY) < min(first.1.height, piece.1.height) / 2 { rows[rows.count - 1].append(piece) } else { rows.append([piece]) }
    }
    return rows.map { $0.sorted { $0.1.minX < $1.1.minX } }
}

func joined(_ rows: [[(String, CGRect)]]) -> (String, [[Double]]) {
    var text = "", count = 0, places = [[Double]](), last: CGRect?
    for row in rows {
        if let last, let next = row.first?.1 { text += last.minY - next.maxY > next.height * 0.9 ? "\n\n" : "\n"; count = text.unicodeScalars.count }
        for (i, (words, p)) in row.enumerated() {
            if i > 0 { text += "\t"; count += 1 }
            let end = count + words.unicodeScalars.count
            places.append([Double(count), Double(end), p.minX, p.minY, p.width, p.height])
            text += words
            count = end
        }
        last = row.first?.1
    }
    return (text, places)
}

/// A picture file, turned the way it was taken, no larger than needed, and on white where it is see-through.
func opened(_ data: Data) -> CGImage? {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                                                       kCGImageSourceThumbnailMaxPixelSize: 4000] as CFDictionary) else { return nil }
    return mark(image, [])
}

/// What macOS says a picture shows. It gives a name only where 9 of 10 such names are right.
func looks(_ image: CGImage) -> [String] {
    let request = VNClassifyImageRequest()
    try? VNImageRequestHandler(cgImage: image).perform([request])
    return (request.results ?? []).filter { $0.hasMinimumRecall(0.01, forPrecision: 0.9) }.prefix(8).map { $0.identifier.replacingOccurrences(of: "_", with: " ") }
}

/// The day on which the camera took it.
func made(_ data: Data) -> String {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil), let facts = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
          let camera = facts[kCGImagePropertyExifDictionary] as? [CFString: Any], let said = camera[kCGImagePropertyExifDateTimeOriginal] as? String, said.count >= 10 else { return "" }
    let day = said.prefix(10).replacingOccurrences(of: ":", with: "-")
    return day.range(of: "^[12][0-9]{3}-[01][0-9]-[0-3][0-9]$", options: .regularExpression) != nil ? day : ""
}

func small(_ data: Data) -> String {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true, kCGImageSourceThumbnailMaxPixelSize: 360] as CFDictionary),
          let plain = mark(image, []) else { return "" }
    return NSBitmapImageRep(cgImage: plain).representation(using: .jpeg, properties: [.compressionFactor: 0.75])?.base64EncodedString() ?? ""
}

func own(_ page: PDFPage) -> String? {
    guard let text = page.string, text.trimmingCharacters(in: .whitespacesAndNewlines).count >= 20 else { return nil }
    return text
}

/// Python counts characters as Unicode scalars, and PDFKit as UTF-16.
func range(_ text: String, _ start: Int, _ end: Int) -> NSRange {
    let all = text.unicodeScalars
    let from = all.index(all.startIndex, offsetBy: start, limitedBy: all.endIndex) ?? all.endIndex
    let to = all.index(all.startIndex, offsetBy: max(start, end), limitedBy: all.endIndex) ?? all.endIndex
    return NSRange(from..<to, in: text)
}

func mark(_ image: CGImage, _ places: [CGRect]) -> CGImage? {
    guard let canvas = CGContext(data: nil, width: image.width, height: image.height, bitsPerComponent: 8, bytesPerRow: 0,
                                 space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
    let whole = CGRect(x: 0, y: 0, width: image.width, height: image.height)
    canvas.setFillColor(CGColor(gray: 1, alpha: 1))
    canvas.fill(whole)
    canvas.draw(image, in: whole)
    canvas.setBlendMode(.multiply)
    canvas.setFillColor(CGColor(red: 1, green: 0.88, blue: 0.42, alpha: 1))
    for p in places {
        canvas.fill(CGRect(x: p.minX * whole.width, y: p.minY * whole.height, width: p.width * whole.width, height: p.height * whole.height).insetBy(dx: -3, dy: -2))
    }
    return canvas.makeImage()
}

func show(_ image: CGImage?) {
    guard let image, let data = NSBitmapImageRep(cgImage: image).representation(using: .jpeg, properties: [.compressionFactor: 0.82]) else { stop("This page can't be drawn.") }
    say(["image": data.base64EncodedString()])
}

let words = CommandLine.arguments
guard words.count >= 3, let data = FileManager.default.contents(atPath: words[2]) else { stop("The file can't be opened.") }
let isPDF = data.prefix(1024).range(of: Data("%PDF-".utf8)) != nil
let still = isPDF ? nil : opened(data)
let file = isPDF ? PDFDocument(data: data) : nil
if isPDF {
    guard let file else { stop("This PDF is damaged.") }
    if file.isLocked { stop("This PDF has a password. Save a copy without one, then add that.") }
    if file.pageCount > most { stop("This PDF has more than \(most) pages. Split it first.") }
} else if still == nil { stop("This isn't a PDF or a picture.") }

if words[1] == "text" {
    for number in 0..<(file?.pageCount ?? 1) {
        autoreleasepool {
            let page = file?.page(at: number), text = page.flatMap(own)
            let seen = text == nil ? (still ?? page.flatMap { picture($0, width: 2200) }).map { joined(lines($0)) } : nil
            var out: [String: Any] = ["page": number + 1, "text": text ?? seen?.0 ?? "", "places": seen?.1 ?? []]
            if let still { out["looks"] = looks(still); out["made"] = made(data); out["small"] = small(data) }
            say(out)
        }
    }
} else if words[1] == "page", words.count >= 5, let number = Int(words[3]), number > 0, number <= file?.pageCount ?? 1 {
    let page = file?.page(at: number - 1)
    guard let image = still ?? page.flatMap({ picture($0, width: 1600) }) else { stop("This page can't be drawn.") }
    if words.count == 6, let page, let text = own(page), let start = Int(words[4]), let end = Int(words[5]), start >= 0, end >= 0 {
        let turn = page.transform(for: .cropBox), upright = page.bounds(for: .cropBox).applying(turn)
        let chosen = end > start ? page.selection(for: range(text, start, end))?.selectionsByLine() ?? [] : []
        show(mark(image, chosen.map { line in
            let r = line.bounds(for: page).applying(turn)
            return CGRect(x: (r.minX - upright.minX) / upright.width, y: (r.minY - upright.minY) / upright.height, width: r.width / upright.width, height: r.height / upright.height)
        }))
    } else {
        let places = (try? JSONSerialization.jsonObject(with: Data(words[4].utf8)) as? [[Double]]) ?? []
        show(mark(image, places.filter { $0.count == 4 }.map { CGRect(x: $0[0], y: $0[1], width: $0[2], height: $0[3]) }))
    }
} else { stop("Unknown command, or no such page.") }
