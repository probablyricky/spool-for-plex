import Foundation
import AVFoundation
import AppKit

let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("usage: frameextract input output [seconds]\n", stderr)
    exit(2)
}
let input = URL(fileURLWithPath: args[1])
let output = URL(fileURLWithPath: args[2])
let seconds = args.count > 3 ? Double(args[3]) ?? 0.5 : 0.5
let asset = AVURLAsset(url: input)
let generator = AVAssetImageGenerator(asset: asset)
generator.appliesPreferredTrackTransform = true
generator.requestedTimeToleranceBefore = CMTime(seconds: 0.25, preferredTimescale: 600)
generator.requestedTimeToleranceAfter = CMTime(seconds: 0.25, preferredTimescale: 600)
do {
    let image = try generator.copyCGImage(at: CMTime(seconds: seconds, preferredTimescale: 600), actualTime: nil)
    let rep = NSBitmapImageRep(cgImage: image)
    guard let data = rep.representation(using: .jpeg, properties: [.compressionFactor: 0.82]) else {
        fputs("could not encode jpeg\n", stderr)
        exit(3)
    }
    try data.write(to: output)
} catch {
    fputs("extract failed: \(error.localizedDescription)\n", stderr)
    exit(4)
}
