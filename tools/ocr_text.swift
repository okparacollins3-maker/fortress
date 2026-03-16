import AppKit
import Foundation
import Vision

if CommandLine.arguments.count < 2 {
    fputs("usage: ocr_text.swift IMAGE_PATH\n", stderr)
    exit(2)
}

let imagePath = CommandLine.arguments[1]
let imageURL = URL(fileURLWithPath: imagePath)

guard let image = NSImage(contentsOf: imageURL) else {
    fputs("failed to load image: \(imagePath)\n", stderr)
    exit(1)
}

guard
    let tiff = image.tiffRepresentation,
    let bitmap = NSBitmapImageRep(data: tiff),
    let cgImage = bitmap.cgImage
else {
    fputs("failed to decode image: \(imagePath)\n", stderr)
    exit(1)
}

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
request.recognitionLanguages = ["en-US"]

let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
do {
    try handler.perform([request])
} catch {
    fputs("vision error: \(error)\n", stderr)
    exit(1)
}

let width = CGFloat(cgImage.width)
let height = CGFloat(cgImage.height)
let observations = request.results ?? []

var rows: [[String: Any]] = []
for observation in observations {
    guard let candidate = observation.topCandidates(1).first else {
        continue
    }
    let box = observation.boundingBox
    let x = box.origin.x * width
    let y = (1.0 - box.origin.y - box.size.height) * height
    let w = box.size.width * width
    let h = box.size.height * height
    rows.append([
        "text": candidate.string,
        "confidence": candidate.confidence,
        "x": x,
        "y": y,
        "width": w,
        "height": h,
    ])
}

let data = try JSONSerialization.data(withJSONObject: rows, options: [.prettyPrinted, .sortedKeys])
FileHandle.standardOutput.write(data)
