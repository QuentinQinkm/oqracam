// Writes one 720 x 720 QR code PNG (level M), then reads it back to prove it scans.
//
//     swift scripts/make-qr.swift <url> <out.png>
import CoreImage
import CoreImage.CIFilterBuiltins
import Foundation

let arguments = CommandLine.arguments
guard arguments.count == 3 else { fatalError("Usage: make-qr.swift <url> <out.png>") }
let url = arguments[1], output = URL(fileURLWithPath: arguments[2])

let filter = CIFilter.qrCodeGenerator()
filter.message = Data(url.utf8)
filter.correctionLevel = "M"
guard let code = filter.outputImage else { fatalError("No QR code for \(url)") }

// Whole-number scaling keeps every module the same size. The rest of the canvas is the
// quiet zone, at least the four modules scanners expect.
let side: CGFloat = 720
let scale = (side / (code.extent.width + 8)).rounded(.down)
let scaled = code.samplingNearest().transformed(by: .init(scaleX: scale, y: scale))
let inset = ((side - scaled.extent.width) / 2).rounded(.down)
let canvas = CGRect(x: 0, y: 0, width: side, height: side)
let image = scaled
    .transformed(by: .init(translationX: inset - scaled.extent.minX, y: inset - scaled.extent.minY))
    .composited(over: CIImage(color: .white).cropped(to: canvas))
    .cropped(to: canvas)

let context = CIContext()
try context.writePNGRepresentation(of: image, to: output, format: .L8, colorSpace: CGColorSpaceCreateDeviceGray())

let detector = CIDetector(ofType: CIDetectorTypeQRCode, context: context)
let read = CIImage(contentsOf: output).flatMap { detector?.features(in: $0).first as? CIQRCodeFeature }?.messageString
guard read == url else { fatalError("\(output.lastPathComponent) reads back as \(read ?? "nothing")") }
