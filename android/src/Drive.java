package es.semem.publica;

import android.accounts.*;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Bundle;
import java.io.*;
import java.net.*;
import java.security.*;
import org.json.*;

final class Drive {
    static final String SCOPE="oauth2:https://www.googleapis.com/auth/drive.file";
    static final String API="https://www.googleapis.com/drive/v3/files";
    static final String AUTHORITY="www.googleapis.com";
    final String token;
    final Registro log;
    Drive(Context ctx,Registro log) throws Exception {
        this.log=log;
        String name=ctx.getSharedPreferences("app",0).getString("cuenta","");
        if(name.isEmpty()) throw new IOException("Selecciona una cuenta de Drive");
        Bundle b=AccountManager.get(ctx).getAuthToken(new Account(name,"com.google"),SCOPE,null,false,null,null).getResult();
        token=b.getString(AccountManager.KEY_AUTHTOKEN);
        if(token==null) throw new IOException("Google necesita autorización. Pulsa Conectar Drive.");
    }
    String id(String key) throws Exception {
        String id=log.remote(key);
        if(id!=null)return id;
        JSONObject generated=Net.response(Net.open(API+"/generateIds?count=1&space=drive","GET",token));
        log.reserve(key,generated.getJSONArray("ids").getString(0));
        return log.remote(key);
    }
    JSONObject metadata(String id) throws Exception {
        HttpURLConnection c=Net.open(API+"/"+Net.enc(id)+"?fields=id,name,size,md5Checksum,parents,trashed","GET",token);
        if(c.getResponseCode()==404){c.disconnect();return null;}
        JSONObject f=Net.response(c);
        if(f.optBoolean("trashed")) throw new IOException("El destino de Drive está en la papelera");
        return f;
    }
    String folder(String name) throws Exception {
        String key="carpeta/"+name, id=id(key);
        if(metadata(id)!=null) return id;
        HttpURLConnection c=Net.open(API+"?fields=id","POST",token);
        Net.send(c,"application/json",Net.obj("id",id,"name",name,"mimeType","application/vnd.google-apps.folder").toString());
        Net.response(c);
        return id;
    }
    static String md5(File src) throws Exception {
        MessageDigest d=MessageDigest.getInstance("MD5");
        try(InputStream f=new FileInputStream(src)){
            byte[] buf=new byte[65536]; int n;
            while((n=f.read(buf))!=-1) d.update(buf,0,n);
        }
        StringBuilder s=new StringBuilder();
        for(byte b:d.digest())s.append(String.format(java.util.Locale.ROOT,"%02x",b & 255));
        return s.toString();
    }
    static void validate(JSONObject f,File source,String folder,String digest) throws Exception {
        JSONArray parents=f.getJSONArray("parents");
        if(f.getLong("size")!=source.length() || !digest.equalsIgnoreCase(f.getString("md5Checksum")) || parents.length()!=1 || !folder.equals(parents.getString(0)))
            throw new IOException("El tamaño, la huella o la carpeta de Drive no coinciden");
    }
    void upload(String key,String name,String mime,File file,String folder,boolean requireFreshTransfer,JSONObject properties,long recorded) throws Exception {
        String fileId=id(key), digest=md5(file);
        JSONObject meta=metadata(fileId);
        if(meta!=null) validate(meta,file,folder,digest);
        if(meta==null || requireFreshTransfer) {
            String fields="id,size,md5Checksum,parents";
            String endpoint="https://www.googleapis.com/upload/drive/v3/files";
            if(meta!=null) endpoint+="/"+Net.enc(fileId);
            HttpURLConnection start=Net.open(endpoint+"?uploadType=resumable&fields="+fields,"POST",token);
            if(meta!=null) start.setRequestProperty("X-HTTP-Method-Override","PATCH");
            start.setRequestProperty("X-Upload-Content-Type",mime);
            start.setRequestProperty("X-Upload-Content-Length",String.valueOf(file.length()));
            JSONObject body=meta==null?Net.obj("id",fileId,"name",name,"mimeType",mime,"parents",new JSONArray().put(folder)):new JSONObject();
            body.put("properties",properties);
            if(recorded>0)body.put("modifiedTime",java.time.Instant.ofEpochMilli(recorded).toString());
            Net.send(start,"application/json",body.toString());
            Net.check(start); String location=start.getHeaderField("Location"); start.disconnect();
            if(location==null || !AUTHORITY.equalsIgnoreCase(new URL(location).getHost())) throw new IOException("Sesión de subida de Drive inesperada");
            HttpURLConnection put=Net.open(location,"PUT",token);
            try {
                put.setDoOutput(true); put.setFixedLengthStreamingMode(file.length()); put.setRequestProperty("Content-Type",mime);
                try(InputStream in=new FileInputStream(file);OutputStream out=put.getOutputStream()){Net.copy(in,out);}
                Net.check(put);
            } finally {put.disconnect();}
            meta=metadata(fileId);
        }
        if(meta==null)throw new IOException("Drive no confirma el archivo");
        validate(meta,file,folder,digest);
    }
}
