package com.ttgames.oceaninvasion;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.net.Proxy;
import java.net.URI;
import java.util.concurrent.TimeUnit;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;

@CapacitorPlugin(name = "TTGamesLAN")
public class LANPlugin extends Plugin {
    private final OkHttpClient client = new OkHttpClient.Builder()
        .proxy(Proxy.NO_PROXY)
        .followRedirects(false)
        .connectTimeout(8, TimeUnit.SECONDS)
        .build();
    private WebSocket socket;
    private String connectionId = "";

    private static boolean localRoom(String value) {
        if (value == null) return false;
        URI uri;
        try {
            uri = URI.create(value);
        } catch (IllegalArgumentException error) {
            return false;
        }
        String host = uri.getHost();
        if (!"ws".equals(uri.getScheme()) || !"/ws".equals(uri.getPath()) || host == null
            || uri.getRawUserInfo() != null || uri.getRawQuery() != null || uri.getRawFragment() != null
            || uri.getPort() == 0 || uri.getPort() > 65535) return false;

        String[] parts = host.split("\\.");
        if (parts.length != 4) return false;
        int[] octets = new int[4];
        for (int index = 0; index < parts.length; index++) {
            if (!parts[index].matches("[0-9]{1,3}")) return false;
            octets[index] = Integer.parseInt(parts[index]);
            if (octets[index] > 255 || !String.valueOf(octets[index]).equals(parts[index])) return false;
        }
        return octets[0] == 10 || (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31)
            || (octets[0] == 192 && octets[1] == 168);
    }

    @PluginMethod
    public synchronized void connect(PluginCall call) {
        String id = call.getString("id");
        String url = call.getString("url");
        if (id == null || !localRoom(url)) {
            call.reject("邀请链接必须指向局域网房间");
            return;
        }
        if (socket != null) socket.cancel();
        connectionId = id;
        Request request = new Request.Builder().url(url).header("X-TTgames-App", "1").build();
        socket = client.newWebSocket(request, new WebSocketListener() {
            @Override
            public void onOpen(WebSocket connection, Response response) {
                emit(connection, new JSObject().put("kind", "open"));
            }

            @Override
            public void onMessage(WebSocket connection, String data) {
                emit(connection, new JSObject().put("kind", "message").put("data", data));
            }

            @Override
            public void onClosing(WebSocket connection, int code, String reason) {
                connection.close(code, null);
                closed(connection, code);
            }

            @Override
            public void onFailure(WebSocket connection, Throwable error, Response response) {
                closed(connection, 1006);
            }
        });
        call.resolve();
    }

    @PluginMethod
    public synchronized void send(PluginCall call) {
        String data = call.getString("data");
        if (socket == null || !connectionId.equals(call.getString("id")) || data == null || !socket.send(data)) {
            call.reject("房间连接已关闭");
        } else {
            call.resolve();
        }
    }

    @PluginMethod
    public synchronized void close(PluginCall call) {
        if (socket != null && connectionId.equals(call.getString("id"))) {
            socket.cancel();
            socket = null;
        }
        call.resolve();
    }

    private synchronized void emit(WebSocket connection, JSObject event) {
        if (socket == connection) notifyListeners("socket", event.put("id", connectionId));
    }

    private synchronized void closed(WebSocket connection, int code) {
        if (socket != connection) return;
        emit(connection, new JSObject().put("kind", "close").put("code", code));
        socket = null;
    }

    @Override
    protected synchronized void handleOnDestroy() {
        if (socket != null) socket.cancel();
        socket = null;
        client.dispatcher().executorService().shutdown();
        client.connectionPool().evictAll();
    }
}
