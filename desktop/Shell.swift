import SwiftUI
import AppKit
import Metal
import CoreImage

struct Call: Decodable {
    let started: Double
    let server, tool, source: String
    let admitted, phase: Int
    var outcome: String {
        if admitted == 0 { return "Denied" }
        return [1:"Queued",2:"Sent",3:"Completed",4:"Failed",6:"Uncertain"][phase] ?? "Unknown"
    }
}
struct Step: Decodable {let name, status: String}
struct Check: Decodable {let label, detail:String; let ok:Bool}
struct Report: Decodable {
    let profiles:[String],profile:String
    let calls:[Call], policy:[String:[String]], steps:[Step], local:[Check]
    let status,runner,revision:String
    let sampled:Double
    let run:Int
}
struct Decision: Decodable {let allowed:Bool; let arguments:[Int]}
let project = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
func readBridge<T:Decodable>(_ args:[String], _:T.Type) throws -> T {
    let p=Process(), out=Pipe()
    p.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
    p.arguments=["-I",project.appendingPathComponent("desktop/bridge.py").path]+args
    p.currentDirectoryURL=project
    p.environment=["PATH":"/usr/bin:/bin","HOME":NSHomeDirectory()]
    p.standardOutput=out
    try p.run()
    let data=out.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    guard p.terminationStatus == 0 else {throw CocoaError(.fileReadUnknown)}
    return try JSONDecoder().decode(T.self,from:data)
}
@MainActor final class Monitor: ObservableObject {
    @Published var report:Report?
    @Published var offline=false
    @Published var filter=""
    @Published var profile="messy-erp"
    @Published var answer:Decision?
    @Published var failure=false
    @Published var testing=false
    @Published var bootStatus = ""
    private var guest: Process?
    func boot() {
        guard guest == nil else { return }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.currentDirectoryURL = project
        process.environment = ["HOME":NSHomeDirectory(),"PATH":"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
                               "RATTLE_BOOT_LOG":project.appendingPathComponent(".build/vm/desktop.log").path]
        process.arguments = ["vm/boot.sh","-display","cocoa"]
        process.terminationHandler = { proc in
            Task { @MainActor in
                self.guest = nil
                self.bootStatus = proc.terminationStatus == 0 ? "Guest closed" : "Check VM image, QEMU and firmware"
            }
        }
        do {
            try process.run()
            guest = process
            bootStatus = "QEMU running"
        } catch {bootStatus = error.localizedDescription}
    }
    private var refreshing = false
    func refresh() async {
        guard !refreshing else {return}
        refreshing = true
        defer {refreshing = false}
        let requested=profile
        let data = await Task.detached {try? readBridge(["snapshot",requested],Report.self)}.value
        guard requested==profile else {return}
        if let data,!data.profile.isEmpty { profile=data.profile }
        offline=data == nil
        if let data {report=data}
    }
    func test(_ bits:[Bool]) async {
        testing=true; failure=false; answer=nil
        let args=["probe"]+bits.map{$0 ? "1":"0"}
        answer=await Task.detached { try? readBridge(args,Decision.self) }.value
        failure=answer == nil; testing=false
    }
}

enum Tool: String,CaseIterable,Identifiable {
    case gate="Gateway", proofs="Proofs", lab="Gate lab", machine="Machine", tasks="Processes"
    var id:String {rawValue}
    var icon:String {
        switch self {
        case .gate:return "point.3.connected.trianglepath.dotted"
        case .proofs:return "checkmark.shield.fill"
        case .lab:return "slider.horizontal.3"
        case .machine:return "cpu.fill"
        case .tasks:return "waveform.path.ecg"
        }
    }
    var tint:Color {
        switch self {
        case .gate:return .cyan
        case .proofs:return .mint
        case .lab:return .orange
        case .machine:return .purple
        case .tasks:return .pink
        }
    }
}

struct Terrain:View {
    var body:some View {
        Canvas { ctx,size in
            let w=size.width,h=size.height
            ctx.fill(Path(CGRect(origin:.zero,size:size)),with:.linearGradient(Gradient(colors:[Color(red:0.025,green:0.065,blue:0.17),Color(red:0.09,green:0.17,blue:0.34),Color(red:0.24,green:0.43,blue:0.54)]),startPoint:.zero,endPoint:CGPoint(x:w,y:h)))
            for n in 0..<135 {
                let t=Double(n)/134
                var p=Path()
                for j in 0...220 {
                    let x=Double(j)/220
                    let wave=sin(x*6+t*4)*0.13 + sin(12*x-3*t)*0.045
                    let y=0.12+t*0.97+wave-0.16*exp(-pow((x-0.8)*6,2))
                    let pt=CGPoint(x:w*x,y:h*y)
                    if j==0 {p.move(to:pt)} else {p.addLine(to:pt)}
                }
                let ink=Color(hue:0.51+0.22*t,saturation:0.64,brightness:0.98)
                ctx.stroke(p,with:.color(ink.opacity(0.23+0.35*pow(sin(t*10),2))),lineWidth:n%10==0 ? 1.3:0.65)
            }
        }.drawingGroup().ignoresSafeArea()
    }
}
struct Tile:View {
    let tool:Tool
    var body:some View {
        Image(systemName:tool.icon).font(.system(size:25,weight:.medium))
            .foregroundStyle(.white).frame(width:52,height:52)
            .background(tool.tint.gradient,in:RoundedRectangle(cornerRadius:15))
            .overlay(RoundedRectangle(cornerRadius:15).stroke(.white.opacity(0.35)))
            .shadow(color:.black.opacity(0.24),radius:4,y:3)
    }
}
private let wallpaper:NSImage? = {
    let dir=project.appendingPathComponent("art")
    for file in ["hall.jpg","hall.png","wallpaper.jpg","wallpaper.png","hall.webp"] {
        if let image=NSImage(contentsOf:dir.appendingPathComponent(file)){return image}
    }
    guard let data = try? Data(contentsOf:dir.appendingPathComponent("lights.json")),
          let scales = try? JSONDecoder().decode([String:Double].self,from:data) else {return nil}
    func plate(_ name:String, _ rgb:[Double]) -> CIImage? {
        guard let image = CIImage(contentsOf:dir.appendingPathComponent(name+".jpg"),options:[.colorSpace:NSNull()]),
              let gain=scales[name],gain.isFinite,gain>0 else {return nil}
        let squared=image.applyingFilter("CIMultiplyCompositing",parameters:[kCIInputBackgroundImageKey:image])
        return squared.applyingFilter("CIColorMatrix",parameters:[
            "inputRVector":CIVector(x:gain*rgb[0],y:0,z:0,w:0),
            "inputGVector":CIVector(x:0,y:gain*rgb[1],z:0,w:0),
            "inputBVector":CIVector(x:0,y:0,z:gain*rgb[2],w:0)])
    }
    guard let wall=plate("wall",[0.95,0.95,1]),let gate=plate("gate",[0.2,0.9,0.76]),
          let windows=plate("windows",[0.55,0.38,0.23]) else {return nil}
    let scene=[gate,windows].reduce(wall){base,light in
        light.applyingFilter("CIAdditionCompositing",parameters:[kCIInputBackgroundImageKey:base])
    }
    guard let image=CIContext().createCGImage(scene,from:wall.extent) else {return nil}
    return NSImage(cgImage:image,size:wall.extent.size)
}()
struct Desktop:View {
    @ObservedObject var model:Monitor
    @Environment(\.openWindow) var open
    @State var selected:Tool = .proofs
    var body:some View {
        ZStack {
            if let image=wallpaper {
                GeometryReader {g in
                    Image(nsImage:image).resizable().scaledToFill().frame(width:g.size.width,height:g.size.height).clipped()
                }.ignoresSafeArea()
            } else {Terrain()}
            VStack(spacing:18) {
                HStack {
                    Image(systemName:"waveform").font(.title)
                    Text("RattleOS").font(.title2.bold())
                    if let report=model.report,!report.profiles.isEmpty {
                        Picker("Profile",selection:$model.profile){
                            ForEach(report.profiles,id:\.self){Text($0)}
                        }.frame(width:210).onChange(of:model.profile){
                            model.filter=""
                            Task {await model.refresh()}
                        }
                    }
                    Spacer()
                    Circle().fill(model.offline ? Color.orange:Color.mint).frame(width:8,height:8)
                    Text(model.offline ? "Snapshot unavailable":"Local runtime")
                    Divider().frame(height:16)
                    Text(Date.now,format:.dateTime.weekday().day().month())
                    TimelineView(.periodic(from:.now,by:1)){ tick in
                        Text(tick.date,style:.time).monospacedDigit()
                    }
                }.padding(.horizontal,22).frame(height:54).background(.ultraThinMaterial)
                HStack(alignment:.top,spacing:25) {
                    VStack(alignment:.leading,spacing:14) {
                        if FileManager.default.fileExists(atPath:project.appendingPathComponent("launcher/desk.html").path) {
                            Button {open(id:"company")} label: {
                                Label("Company apps",systemImage:"building.2.fill")
                            }.buttonStyle(.borderedProminent).controlSize(.large)
                            Divider()
                        }
                        Text("SYSTEM").font(.caption.bold()).tracking(2).opacity(0.7)
                        ForEach(Tool.allCases) { tool in
                            Button {selected=tool} label:{
                                HStack(spacing:12) {
                                    Image(systemName:tool.icon).font(.title3).frame(width:25).foregroundStyle(tool.tint)
                                    Text(tool.rawValue).font(.body.weight(.medium))
                                    Spacer()
                                }.padding(10).background(selected==tool ? Color.white.opacity(0.17):.clear,in:RoundedRectangle(cornerRadius:10))
                            }.buttonStyle(.plain)
                        }
                        Spacer()
                        Button { model.boot() } label: {
                            Label("Boot x86-64 VM",systemImage:"power")
                        }.disabled(model.bootStatus == "QEMU running")
                        if !model.bootStatus.isEmpty {Text(model.bootStatus).font(.caption)}
                        Text("HOST").font(.caption.bold()).tracking(2).opacity(0.7)
                        Text(MTLCreateSystemDefaultDevice()?.name ?? "CPU").font(.title2.bold())
                        Text("macOS · Rust projection").font(.callout)
                        Text("AnTT local checker").font(.callout)
                    }.frame(width:178).padding(18).background(.ultraThinMaterial,in:RoundedRectangle(cornerRadius:22))
                    VStack(spacing:0){
                        HStack {
                            Image(systemName:selected.icon).foregroundStyle(selected.tint)
                            Text(selected.rawValue).font(.headline)
                            Spacer()
                            Button {open(value:selected)} label:{Image(systemName:"macwindow.badge.plus")}
                                .help("Open in a separate window")
                        }.padding(17)
                        Divider()
                        Pane(tool:selected,model:model)
                    }.background(Color(red:0.045,green:0.07,blue:0.125).opacity(0.93),in:RoundedRectangle(cornerRadius:22))
                     .overlay(RoundedRectangle(cornerRadius:22).stroke(.white.opacity(0.15)))
                     .shadow(color:.black.opacity(0.18),radius:20,y:14)
                }.padding(.horizontal,35).padding(.top,8)
                HStack(spacing:15){
                    ForEach(Tool.allCases){ tool in
                        Button {open(value:tool)} label:{Tile(tool:tool)}.buttonStyle(.plain).help("Open "+tool.rawValue)
                    }
                }.padding(12).background(.ultraThinMaterial,in:RoundedRectangle(cornerRadius:24))
                 .overlay(RoundedRectangle(cornerRadius:24).stroke(.white.opacity(0.28))).padding(.bottom,16)
            }
        }.frame(minWidth:940,minHeight:680)
    }
}

struct Pane:View {
    let tool:Tool
    @ObservedObject var model:Monitor
    @State private var right=true
    @State private var active=true
    @State private var approved=false
    @State private var source="All"
    var body: some View {
        ScrollView {
            VStack(alignment:.leading,spacing:15) {
                if model.offline {Text("Data unavailable · showing last known values").foregroundStyle(.orange)}
                if let data=model.report {
                    switch tool {
                    case .proofs: proofs(data)
                    case .gate: gateway(data)
                    case .lab: laboratory
                    case .machine: hardware
                    case .tasks: processes
                    }
                } else if !model.offline {ProgressView()}
            }.frame(maxWidth:.infinity,alignment:.leading).padding(24)
        }.frame(maxWidth:.infinity,maxHeight:.infinity)
    }
    func row(_ a:String,_ b:String,_ color:Color = .secondary)->some View {
        HStack {Text(a);Spacer();Text(b).foregroundStyle(color).monospacedDigit()}.padding(.vertical,3)
    }
    @ViewBuilder func proofs(_ r:Report)->some View {
        HStack {
            Text("Native verification").font(.largeTitle.bold())
            Spacer()
            Text((r.status=="success" && !r.steps.contains(where:{$0.name=="Bootstrap, verify all proof targets and run integration tests" && $0.status=="success"}) ? "unconfirmed":r.status).replacingOccurrences(of:"_",with:" ").capitalized)
                .foregroundStyle(r.status=="failure" ? Color.red:Color.cyan).font(.headline)
        }
        Text(r.runner+"   /   "+r.revision).font(.system(.body,design:.monospaced)).foregroundStyle(.secondary)
        if r.run>0 {
            HStack {
                Link("GitHub run #"+String(r.run),destination:URL(string:"https://github.com/abhinair7-rattleos/RattleOS-Core/actions/runs/"+String(r.run))!)
                Spacer()
                Text("Sampled "+Date(timeIntervalSince1970:r.sampled).formatted()).font(.caption)
            }
        }
        ForEach(r.steps.indices,id:\.self) { i in
            let s=r.steps[i]
            HStack(spacing:12) {
                if s.status=="in_progress" {ProgressView().controlSize(.small)}
                else {Image(systemName:s.status=="success" ? "checkmark.circle.fill":s.status=="pending" ? "circle":"xmark.circle").foregroundStyle(s.status=="success" ? Color.mint:s.status=="pending" ? Color.gray:Color.red)}
                Text(s.name);Spacer();Text(s.status.replacingOccurrences(of:"_",with:" ")).font(.caption.monospaced())
            }
        }
        Divider()
        Text("Local checks").font(.title2.bold())
        ForEach(r.local.indices,id:\.self) {i in
            let check=r.local[i]
            VStack(alignment:.leading){
                row(check.label,check.ok ? "Passed":"Failed",check.ok ? .mint:.red)
                if !check.detail.isEmpty {Text(check.detail).font(.caption).foregroundStyle(.secondary)}
            }
        }
    }
    @ViewBuilder func gateway(_ r:Report)->some View {
        Text("Tool permissions").font(.largeTitle.bold())
        Text(r.profile.isEmpty ? "No profiles configured":r.profile+"   /   Exact matches restrict arguments. * accepts any arguments.").foregroundStyle(.secondary)
        ForEach(r.policy.keys.sorted(),id:\.self){key in
            let names=r.policy[key] ?? []
            row(key,names.isEmpty ? "Default deny":names.joined(separator:", "), names.isEmpty ? .orange:.mint)
        }
        Divider()
        Picker("Source",selection:$source){ForEach(["All","Claude Code","Demo","Policy replay","Gateway"],id:\.self){Text($0)}}.pickerStyle(.segmented)
        TextField("Filter server or tool",text:$model.filter).textFieldStyle(.roundedBorder)
        ForEach(r.calls.indices,id:\.self) {index in
            let c=r.calls[index]
            if (source=="All" || c.source==source) && (model.filter.isEmpty || (c.server+"."+c.tool).localizedCaseInsensitiveContains(model.filter)){
                HStack{
                    Text(Date(timeIntervalSince1970:c.started/1000),style:.time).frame(width:85,alignment:.leading)
                    Text(c.source).frame(width:95,alignment:.leading)
                    Text(c.server+"."+c.tool).font(.system(.callout,design:.monospaced))
                    Spacer()
                    Text(c.outcome).foregroundStyle(c.outcome=="Completed" ? Color.mint:Color.orange)
                }
            }
        }
    }
    @ViewBuilder var laboratory:some View {
        Text("Test a syscall").font(.largeTitle.bold())
        Text("Run the local projection of sys_mcp_call and check the numeric decision against Gate.antt. No tool executes and no permission is saved.").foregroundStyle(.secondary)
        Text("ring 3   /   caller = owner   /   128 bytes of 4096").font(.body.monospaced()).foregroundStyle(.cyan)
        Group {
            Toggle("Tool right",isOn:$right)
            Toggle("Active capability",isOn:$active)
            Toggle("Explicit approval",isOn:$approved)
        }.toggleStyle(.switch).disabled(model.testing)
        Button("Check with AnTT"){
            Task { await model.test([right,active,approved]) }
        }.buttonStyle(.borderedProminent).disabled(model.testing)
        if model.testing { ProgressView() }
        if model.failure {Text("Check failed · no verdict").foregroundStyle(.red)}
        if let result=model.answer {
            Divider()
            Text("Last checked input").foregroundStyle(.secondary)
            Text("sys_mcp_call "+result.arguments.map(String.init).joined(separator:" ")).font(.body.monospaced())
            Text(result.allowed ? "Allow · AnTT checked":"Deny · AnTT checked").font(.title.bold()).foregroundStyle(result.allowed ? Color.mint:Color.orange)
        }
    }
    @ViewBuilder var hardware:some View {
        Text("Local hardware").font(.largeTitle.bold())
        let info=ProcessInfo.processInfo
        row("Processor",String(info.activeProcessorCount)+" active cores")
        row("Physical memory",ByteCountFormatter.string(fromByteCount:Int64(info.physicalMemory),countStyle:.memory))
        row("Graphics",MTLCreateSystemDefaultDevice()?.name ?? "Metal unavailable")
        row("Operating system",info.operatingSystemVersionString)
        row("Uptime",String(Int(info.systemUptime/60))+" min")
        if let a=try? FileManager.default.attributesOfFileSystem(forPath:project.path),let free=a[.systemFreeSize] as? NSNumber,let total=a[.systemSize] as? NSNumber {
            row("Available storage",ByteCountFormatter.string(fromByteCount:free.int64Value,countStyle:.file))
            ProgressView(value:total.doubleValue-free.doubleValue,total:total.doubleValue).tint(.cyan)
        }
    }
    @ViewBuilder var processes:some View {
        Text("Running applications").font(.largeTitle.bold())
        Text("Local GUI processes · read-only").foregroundStyle(.secondary)
        ForEach(NSWorkspace.shared.runningApplications.filter{$0.activationPolicy == .regular},id:\.processIdentifier){ app in
            HStack {
                if let icon=app.icon {Image(nsImage:icon).resizable().frame(width:27,height:27)}
                Text(app.localizedName ?? "Application");Spacer()
                Text("PID "+String(app.processIdentifier)).font(.body.monospaced()).foregroundStyle(.secondary)
            }
        }
    }
}

extension Tool:Codable {}
@main struct RattleDesktop: App {
    @StateObject private var monitor=Monitor()
    private let timer = Timer.publish(every:4,on:.main,in:.common).autoconnect()
    var body:some Scene {
        Window("RattleOS",id:"workspace"){
            Desktop(model:monitor).preferredColorScheme(.dark).task {await monitor.refresh()}
                .onReceive(timer){_ in Task {await monitor.refresh()}}

        }.defaultSize(width:1160,height:800)
        Window("Company apps",id:"company") {
            CompanyWindow().preferredColorScheme(.dark)
        }.defaultSize(width:1200,height:800)
        WindowGroup("RattleOS",for:Tool.self){ $tool in
            if let tool {Pane(tool:tool,model:monitor).frame(minWidth:580,minHeight:420).navigationTitle(tool.rawValue).preferredColorScheme(.dark).onReceive(timer){_ in Task {await monitor.refresh()}}}
        }.defaultSize(width:720,height:600)
    }
}
