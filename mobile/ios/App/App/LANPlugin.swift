import Capacitor
import Foundation

final class GameViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(LANPlugin())
    }
}

@objc(LANPlugin)
final class LANPlugin: CAPPlugin, CAPBridgedPlugin, URLSessionWebSocketDelegate {
    let identifier = "LANPlugin"
    let jsName = "TTGamesLAN"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "connect", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "send", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "close", returnType: CAPPluginReturnPromise),
    ]

    private var socket: URLSessionWebSocketTask?
    private var connectionID = ""
    private lazy var session: URLSession = {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 8
        config.connectionProxyDictionary = [:]
        return URLSession(configuration: config, delegate: self, delegateQueue: .main)
    }()

    private func roomURL(_ value: String) -> URL? {
        guard let url = URL(string: value), url.scheme == "ws", url.path == "/ws",
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              let host = url.host else { return nil }
        let octets = host.split(separator: ".", omittingEmptySubsequences: false).compactMap { UInt8($0) }
        guard octets.count == 4, octets.map({ String($0) }).joined(separator: ".") == host else { return nil }
        let local = octets[0] == 10 || (octets[0] == 172 && (16...31).contains(octets[1]))
            || (octets[0] == 192 && octets[1] == 168)
        return local ? url : nil
    }

    @objc func connect(_ call: CAPPluginCall) {
        guard let id = call.getString("id"), let value = call.getString("url"), let url = roomURL(value) else {
            call.reject("邀请链接必须指向局域网房间")
            return
        }
        DispatchQueue.main.async {
            self.socket?.cancel(with: .normalClosure, reason: nil)
            var request = URLRequest(url: url)
            request.setValue("1", forHTTPHeaderField: "X-TTgames-App")
            let task = self.session.webSocketTask(with: request)
            self.connectionID = id
            self.socket = task
            task.resume()
            call.resolve()
        }
    }

    @objc func send(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard call.getString("id") == self.connectionID, let socket = self.socket,
                  let data = call.getString("data") else {
                call.reject("房间连接已关闭")
                return
            }
            socket.send(.string(data)) { error in
                if let error = error { call.reject(error.localizedDescription) }
                else { call.resolve() }
            }
        }
    }

    @objc func close(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            if call.getString("id") == self.connectionID {
                self.socket?.cancel(with: .normalClosure, reason: nil)
                self.socket = nil
            }
            call.resolve()
        }
    }

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask, didOpenWithProtocol protocolName: String?) {
        guard socket === webSocketTask else { return }
        notifyListeners("socket", data: ["id": connectionID, "kind": "open"])
        receive(webSocketTask)
    }

    private func receive(_ task: URLSessionWebSocketTask) {
        task.receive { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self, self.socket === task else { return }
                switch result {
                case .success(.string(let data)):
                    self.notifyListeners("socket", data: ["id": self.connectionID, "kind": "message", "data": data])
                    self.receive(task)
                case .success:
                    self.receive(task)
                case .failure:
                    self.closed(task)
                }
            }
        }
    }

    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask,
                    didCloseWith closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?) {
        closed(webSocketTask)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if let task = task as? URLSessionWebSocketTask { closed(task) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    private func closed(_ task: URLSessionWebSocketTask) {
        guard socket === task else { return }
        socket = nil
        let code = task.closeCode == .invalid ? 1006 : task.closeCode.rawValue
        notifyListeners("socket", data: ["id": connectionID, "kind": "close", "code": code])
    }
}
