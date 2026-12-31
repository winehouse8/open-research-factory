import PDFKit
for name in CommandLine.arguments.dropFirst() {
    let doc=PDFDocument(url:URL(fileURLWithPath:name))!
    let pages=(0..<min(10,doc.pageCount)).map {doc.page(at:$0)?.string ?? ""}
    try! JSONEncoder().encode(pages).write(to:URL(fileURLWithPath:name+".json"))
}
