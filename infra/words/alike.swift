// Which words mean nearly the same, from the table that macOS brings along. Nothing is sent anywhere or written to disk.
//   {"ask": ["fuel"], "have": ["diesel", "roof"]}  on standard input  ->  [["fuel", "diesel", 0.62]]
import Foundation
import NaturalLanguage

guard let given = try? JSONSerialization.jsonObject(with: FileHandle.standardInput.readDataToEndOfFile()) as? [String: [String]],
      let ask = given["ask"], let have = given["have"], ask.count <= 200, have.count <= 40000,
      let table = NLEmbedding.wordEmbedding(for: .english) else { print("[]"); exit(0) }
let known = have.filter { table.contains($0) }
var out: [[Any]] = []
for a in ask where table.contains(a) {
    for b in known where a != b {
        let apart = table.distance(between: a, and: b, distanceType: .cosine)
        if apart < 1 { out.append([a, b, ((1 - apart * apart / 2) * 1000).rounded() / 1000]) }
    }
}
print(String(decoding: (try? JSONSerialization.data(withJSONObject: out)) ?? Data("[]".utf8), as: UTF8.self))
