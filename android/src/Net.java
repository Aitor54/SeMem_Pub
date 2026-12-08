package es.semem.publica;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import org.json.*;

final class Net {
    static JSONObject obj(Object... pairs) throws JSONException {
        JSONObject out = new JSONObject();
        for (int i = 0; i < pairs.length; i += 2) out.put((String)pairs[i], pairs[i+1]);
        return out;
    }
    static HttpURLConnection open(String url, String method, String token) throws IOException {
        URL dest = new URL(url);
        if (!dest.getProtocol().equals("https")) throw new IOException("El servicio requiere HTTPS");
        HttpURLConnection c = (HttpURLConnection)dest.openConnection();
        c.setConnectTimeout(20000);
        c.setReadTimeout(60000);
        c.setInstanceFollowRedirects(false);
        c.setRequestMethod(method);
        if (token != null) c.setRequestProperty("Authorization","Bearer " + token);
        return c;
    }
    static void send(HttpURLConnection c, String mime, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type",mime);
        c.setFixedLengthStreamingMode(bytes.length);
        try(OutputStream out = c.getOutputStream()) { out.write(bytes); }
    }
    static int check(HttpURLConnection c) throws IOException {
        int status = c.getResponseCode();
        if (status < 200 || status >= 300) throw new IOException(c.getURL().getHost()+" · HTTP "+status);
        return status;
    }
    static JSONObject response(HttpURLConnection c) throws Exception {
        check(c);
        boolean sse = String.valueOf(c.getContentType()).contains("event-stream");
        try(BufferedReader reader = new BufferedReader(new InputStreamReader(c.getInputStream(),StandardCharsets.UTF_8))) {
            StringBuilder buf = new StringBuilder();
            String line;
            while ((line=reader.readLine()) != null) {
                if (sse && line.startsWith("data:")) {
                    JSONObject msg = new JSONObject(line.substring(5).trim());
                    if (msg.has("result") || msg.has("error")) return msg;
                } else if (!sse) buf.append(line);
                if (buf.length()>8000000) throw new IOException("Respuesta demasiado grande");
            }
            return buf.length()==0 ? new JSONObject() : new JSONObject(buf.toString());
        } finally { c.disconnect(); }
    }
    static String enc(String s) throws Exception {return URLEncoder.encode(s,"UTF-8");}
    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[65536];
        int n;
        while ((n=in.read(buf))!=-1) {
            if (Thread.currentThread().isInterrupted()) throw new InterruptedIOException();
            out.write(buf,0,n);
        }
    }
    static String safe(Exception e) {
        String m=e.getMessage();
        if (e instanceof SecurityException) return "Permiso denegado. Vuelve a autorizar el acceso.";
        if (m!=null && !m.contains("://") && !m.contains("token=") && m.length()<180) return m;
        return e.getClass().getSimpleName();
    }
}
