package es.semem.publica;

import android.content.*;
import android.net.Uri;
import android.security.keystore.*;
import android.util.Base64;
import org.json.*;
import java.io.*;
import java.net.*;
import java.security.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

final class Plaud {
    static final String BASE="https://mcp.plaud.ai", MCP=BASE+"/mcp", BACK="es.semem.publica://plaud/callback";
    final SharedPreferences p;
    String session,access;
    int seq;
    Plaud(Context ctx) {p=ctx.getSharedPreferences("plaud",0);}
    static String b64(byte[] b) {return Base64.encodeToString(b,Base64.URL_SAFE|Base64.NO_WRAP|Base64.NO_PADDING);}
    static String random() {byte[] b=new byte[32]; new SecureRandom().nextBytes(b); return b64(b);}
    static synchronized SecretKey key() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore"); ks.load(null);
        if (ks.containsAlias("plaud")) return (SecretKey)ks.getKey("plaud",null);
        KeyGenerator kg=KeyGenerator.getInstance("AES","AndroidKeyStore");
        kg.init(new KeyGenParameterSpec.Builder("plaud",KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build());
        return kg.generateKey();
    }
    static String protect(String s) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding"); c.init(Cipher.ENCRYPT_MODE,key());
        return b64(c.getIV())+"."+b64(c.doFinal(s.getBytes("UTF-8")));
    }
    static String reveal(String s) throws Exception {
        String[] parts=s.split("\\.");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.URL_SAFE)));
        return new String(c.doFinal(Base64.decode(parts[1],Base64.URL_SAFE)),"UTF-8");
    }
    Uri begin() throws Exception {
        HttpURLConnection c=Net.open(BASE+"/register","POST",null);
        JSONObject request=Net.obj("client_name","Segunda Memoria Android","redirect_uris",new JSONArray().put(BACK),
          "grant_types",new JSONArray().put("authorization_code").put("refresh_token"),"response_types",new JSONArray().put("code"),"token_endpoint_auth_method","none");
        Net.send(c,"application/json",request.toString());
        String id=Net.response(c).getString("client_id"), state=random(), verifier=random();
        p.edit().putString("pending_id",id).putString("state",state).putString("verifier",protect(verifier)).commit();
        return Uri.parse(BASE+"/authorize").buildUpon().appendQueryParameter("response_type","code").appendQueryParameter("client_id",id)
          .appendQueryParameter("redirect_uri",BACK).appendQueryParameter("state",state).appendQueryParameter("resource",MCP)
          .appendQueryParameter("code_challenge",b64(MessageDigest.getInstance("SHA-256").digest(verifier.getBytes("UTF-8")))).appendQueryParameter("code_challenge_method","S256").build();
    }
    JSONObject exchange(String form) throws Exception {
        HttpURLConnection c=Net.open(BASE+"/token","POST",null);
        Net.send(c,"application/x-www-form-urlencoded",form+"&resource="+Net.enc(MCP));
        return Net.response(c);
    }
    void finish(Uri u) throws Exception {
        String state=p.getString("state","");
        if (state.isEmpty() || !state.equals(u.getQueryParameter("state")) || u.getQueryParameter("code")==null) throw new IOException("Autorización PLAUD cancelada o caducada");
        String id=p.getString("pending_id","");
        JSONObject result=exchange("grant_type=authorization_code&client_id="+Net.enc(id)+"&code="+Net.enc(u.getQueryParameter("code"))+"&redirect_uri="+Net.enc(BACK)+"&code_verifier="+Net.enc(reveal(p.getString("verifier",""))));
        p.edit().putString("id",id).putString("refresh",protect(result.getString("refresh_token"))).remove("state").remove("pending_id").remove("verifier").commit();
    }
    void connect() throws Exception {
        String refresh=p.getString("refresh",null);
        if (refresh==null) throw new IOException("Autoriza PLAUD en la aplicación");
        JSONObject token=exchange("grant_type=refresh_token&client_id="+Net.enc(p.getString("id",""))+"&refresh_token="+Net.enc(reveal(refresh)));
        if (token.has("refresh_token")) p.edit().putString("refresh",protect(token.getString("refresh_token"))).commit();
        access=token.getString("access_token");
        rpc("initialize",Net.obj("protocolVersion","2025-03-26","capabilities",new JSONObject(),"clientInfo",Net.obj("name","segunda-memoria","version","1.0")),false);
        rpc("notifications/initialized",new JSONObject(),true);
    }
    JSONObject rpc(String method,JSONObject params,boolean notify) throws Exception {
        JSONObject body=Net.obj("jsonrpc","2.0","method",method,"params",params);
        if (!notify) body.put("id",++seq);
        HttpURLConnection c=Net.open(MCP,"POST",access);
        c.setRequestProperty("Accept","application/json, text/event-stream");
        c.setRequestProperty("MCP-Protocol-Version","2025-03-26");
        if (session!=null) c.setRequestProperty("Mcp-Session-Id",session);
        Net.send(c,"application/json",body.toString());
        Net.check(c);
        if(c.getHeaderField("Mcp-Session-Id")!=null) session=c.getHeaderField("Mcp-Session-Id");
        if(notify){c.disconnect();return new JSONObject();}
        JSONObject msg=Net.response(c);
        if(msg.has("error")) throw new IOException("PLAUD rechazó "+method);
        return msg.getJSONObject("result");
    }
    Object tool(String name,JSONObject args) throws Exception {
        JSONObject result=rpc("tools/call",Net.obj("name",name,"arguments",args),false);
        if(result.optBoolean("isError")) throw new IOException("PLAUD no pudo completar "+name);
        if(!result.isNull("structuredContent")) return result.get("structuredContent");
        StringBuilder text=new StringBuilder();
        JSONArray blocks=result.getJSONArray("content");
        for(int i=0;i<blocks.length();i++) text.append(blocks.getJSONObject(i).optString("text",""));
        return new JSONTokener(text.toString()).nextValue();
    }
    JSONArray list(int page) throws Exception {
        Object data=tool("list_files",Net.obj("page",page,"page_size",20));
        return data instanceof JSONArray?(JSONArray)data:((JSONObject)data).getJSONArray("data");
    }
    void download(String id,File target) throws Exception {
        JSONObject file=(JSONObject)tool("get_file",Net.obj("file_id",id));
        String url=file.optString("presigned_url","");
        if(!url.startsWith("https://")) throw new IOException("Audio PLAUD aún no disponible");
        HttpURLConnection c=Net.open(url,"GET",null);
        try {Net.check(c); try(InputStream in=c.getInputStream(); OutputStream out=new FileOutputStream(target)){Net.copy(in,out);}}
        finally {c.disconnect();}
        if(target.length()==0) throw new IOException("PLAUD devolvió un audio vacío");
    }
}
