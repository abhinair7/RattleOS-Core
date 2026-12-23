// Finds the thing that a photograph shows. Needs a Mac; works without a network.  swiftc -O cut.swift -o cut && ./cut photo.jpg mask.png
import AppKit
import CoreImage
import Vision

let args = CommandLine.arguments
let image = CIImage(contentsOf: URL(fileURLWithPath: args[1]))!
let handler = VNImageRequestHandler(ciImage: image)
let ask = VNGenerateForegroundInstanceMaskRequest()
try handler.perform([ask])
guard let found = ask.results?.first else { fatalError("nothing stands out in \(args[1])") }
let mask = CIImage(cvPixelBuffer: try found.generateScaledMaskForImage(forInstances: found.allInstances, from: handler))
try CIContext().pngRepresentation(of: mask, format: .L8, colorSpace: CGColorSpace(name: CGColorSpace.linearGray)!)!.write(to: URL(fileURLWithPath: args[2]))
