import SwiftUI
import UniformTypeIdentifiers
typealias Stored<T> = SwiftUI.State<T>

@main struct PianoPages: App {
    var body: some Scene {
        Window("Piano Pages", id: "main") {
            Studio()
        }.windowResizability(.contentSize)
    }
}

struct Studio: View {
    @Stored private var web = false
    @Stored private var link = ""
    @Stored private var file: URL?
    @Stored private var title = ""
    @Stored private var engine = "bytedance"
    @Stored private var pdf = false
    @Stored private var task: Process?
    @Stored private var percent = 0
    @Stored private var detail = "Choose a solo piano performance"
    @Stored private var history = [String]()
    @Stored private var result: URL?
    @Stored private var failure = ""
    private var input: String { web ? link.trimmingCharacters(in: .whitespacesAndNewlines) : file?.path ?? "" }
    private var busy: Bool { task != nil }
    private let accent = Color(red:0.09,green:0.49,blue:0.45)
    var body: some View {
        VStack(alignment:.leading,spacing:18) {
            HStack(spacing:14) {
                Image(systemName:"pianokeys").font(.system(size:32)).foregroundStyle(.white)
                    .frame(width:58,height:58).background(accent,in:RoundedRectangle(cornerRadius:15))
                VStack(alignment:.leading,spacing:3) {
                    Text("Piano Pages").font(.system(size:27,weight:.semibold,design:.serif))
                    Text("Solo piano transcription").foregroundStyle(.secondary)
                }
            }
            VStack(alignment:.leading,spacing:14) {
                Picker("Source",selection:$web) {
                    Text("Local file").tag(false)
                    Text("YouTube link").tag(true)
                }.pickerStyle(.segmented).labelsHidden()
                if web {
                    TextField("https://www.youtube.com/watch?v=…",text:$link)
                    Text("Use a single video you have permission to download.").font(.caption).foregroundStyle(.secondary)
                } else {
                    HStack {
                        Image(systemName:"waveform").foregroundStyle(accent)
                        Text(file?.lastPathComponent ?? "MP3, WAV or MP4").lineLimit(1).truncationMode(.middle)
                        Spacer()
                        Button("Choose file…") {
                            let p = NSOpenPanel()
                            p.allowedContentTypes = [.mp3,.wav,.mpeg4Movie]
                            if p.runModal() == .OK { file=p.url; result=nil; title="" }
                        }
                    }
                }
                Divider()
                Picker("Recognition",selection:$engine) {
                    Text("ByteDance · Piano").tag("bytedance")
                    Text("Basic Pitch · Fast").tag("basic-pitch")
                }
                Picker("Save as",selection:$pdf) {
                    Text("MIDI").tag(false)
                    Text("PDF score").tag(true)
                }.pickerStyle(.segmented)
                if pdf { TextField("Score title (optional)",text:$title) }
                Text(pdf ? "Two piano staves with estimated rhythm and hand positions." : "Original performance timing and note velocities.").foregroundStyle(.secondary)
            }.padding(18).background(.background,in:RoundedRectangle(cornerRadius:14)).disabled(busy)
            HStack {
                Text(detail).fontWeight(.medium)
                Spacer()
                Text("\(percent)%").monospacedDigit()
            }
            ProgressView(value:Double(percent),total:100).tint(accent)
            ScrollView {
                VStack(alignment:.leading,spacing:5) {
                    if history.isEmpty { Text("Conversion steps will appear here.").foregroundStyle(.secondary) }
                    ForEach(Array(history.reversed().enumerated()),id: \.offset) { _, message in
                        Text(message).font(.callout).foregroundStyle(.secondary)
                    }
                }.frame(maxWidth:.infinity,alignment:.leading)
            }.frame(height:84)
            HStack {
                if let result {
                    Button("Open file") { NSWorkspace.shared.open(result) }
                    Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([result]) }
                }
                Spacer()
                if busy {
                    Button("Cancel") { task?.terminate(); task=nil; detail="Cancelled"; percent=0 }
                } else {
                    Button(pdf ? "Convert to PDF…" : "Convert to MIDI…",action:start)
                        .buttonStyle(.borderedProminent).tint(accent).keyboardShortcut(.defaultAction).disabled(input.isEmpty)
                }
            }
        }.padding(26).frame(width:550)
        .alert("Conversion failed",isPresented:Binding(get:{ !failure.isEmpty },set:{if !$0 { failure="" }})) {
            Button("OK") { failure="" }
        } message: { Text(failure) }
        .onReceive(NotificationCenter.default.publisher(for:NSApplication.willTerminateNotification)) { _ in task?.terminate() }
    }

    func start() {
        let panel=NSSavePanel()
        panel.allowedContentTypes = [pdf ? .pdf : UTType(filenameExtension:"mid")!]
        let name = web ? "Piano" : file?.deletingPathExtension().lastPathComponent ?? "Piano"
        panel.nameFieldStringValue = name + (pdf ? ".pdf" : ".mid")
        guard panel.runModal() == .OK, let dest=panel.url else { return }
        let root=Bundle.main.resourceURL!
        let proc=Process(), pipe=Pipe()
        proc.executableURL=root.appendingPathComponent("runtime/bin/python3")
        proc.arguments=["-Bsu",root.appendingPathComponent("worker.py").path,web ? "web":"local",input,dest.path,engine,title]
        proc.currentDirectoryURL=FileManager.default.temporaryDirectory
        proc.standardOutput=pipe
        proc.standardError=pipe
        result=nil; percent=1; history=[]; detail="Starting conversion"; task=proc
        do { try proc.run() } catch { failure=error.localizedDescription; task=nil; return }
        Task { @MainActor in
            var errorText="", last=""
            do {
                for try await line in pipe.fileHandleForReading.bytes.lines {
                    guard task === proc else { return }
                    if line.hasPrefix("!") { errorText=String(line.dropFirst()) }
                    last=line
                    let chunks=line.split(separator:" ")
                    if line.hasPrefix("@"),let token=chunks.first,let value=Int(token.dropFirst()) {
                        percent=max(percent,value)
                        detail=chunks.dropFirst().joined(separator:" ")
                        if history.last != detail { history.append(detail) }
                    } else if line.hasPrefix("Segment "),chunks.count==4,let n=Int(chunks[1]),let total=Int(chunks[3]),total>0 {
                        percent=26+48*n/total
                        detail="Recognizing notes · segment \(n) of \(total)"
                    }
                }
            } catch { errorText=error.localizedDescription }
            guard task === proc else { return }
            proc.waitUntilExit()
            task=nil
            if proc.terminationStatus==0 && percent==100 { result=dest }
            else { detail="Conversion failed"; failure=errorText.isEmpty ? "Could not convert this source. "+last : errorText }
        }
    }
}
