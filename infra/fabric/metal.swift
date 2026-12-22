import Foundation
import Metal

guard let device = MTLCreateSystemDefaultDevice(), let queue = device.makeCommandQueue(),
      let command = queue.makeCommandBuffer(), let encoder = command.makeBlitCommandEncoder(),
      let buffer = device.makeBuffer(length: 256, options: .storageModeShared) else { exit(1) }
encoder.fill(buffer: buffer, range: 0..<256, value: 0x5a)
encoder.endEncoding()
command.commit()
command.waitUntilCompleted()
guard command.status == .completed,
      (0..<256).allSatisfy({ buffer.contents().load(fromByteOffset: $0, as: UInt8.self) == 0x5a }) else { exit(2) }
let limit = device.recommendedMaxWorkingSetSize
let used = UInt64(device.currentAllocatedSize)
let report: [String: Any] = ["name": device.name, "id": String(device.registryID), "available": limit > used ? limit - used : 0]
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: report))
