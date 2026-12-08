package es.semem.publica;

import android.Manifest;
import android.app.*;
import android.app.job.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;

public final class Avisos extends JobService {
    static final int JOB=71;
    static final String CHANNEL="semem-avisos", REMINDERS="semem-recordatorios";
    private Thread active;
    static SharedPreferences prefs(Context c){ return c.getSharedPreferences("avisos",Context.MODE_PRIVATE); }

    static String base(String raw) {
        Uri u=Uri.parse(raw.trim());
        if (!"https".equals(u.getScheme()) || u.getHost()==null || !u.getHost().endsWith(".ts.net")
                || u.getPort()!=8443 || u.getUserInfo()!=null || u.getQuery()!=null || u.getFragment()!=null
                || !(u.getPath()==null || u.getPath().isEmpty() || u.getPath().equals("/")))
            throw new IllegalArgumentException("Utiliza la dirección HTTPS del asistente de acceso móvil.");
        return "https://"+u.getHost()+":8443";
    }

    private static JSONObject request(String url,String token,JSONObject post) throws Exception {
        HttpURLConnection conn=(HttpURLConnection)new URL(url).openConnection();
        conn.setInstanceFollowRedirects(false);
        conn.setConnectTimeout(15000);conn.setReadTimeout(30000);
        try {
            if(token!=null)conn.setRequestProperty("Authorization","Bearer "+token);
            if(post!=null){
                conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","application/json");
                try(OutputStream out=conn.getOutputStream()){out.write(post.toString().getBytes(StandardCharsets.UTF_8));}
            }
            int status=conn.getResponseCode();
            if(status==401)throw new SecurityException("Acceso retirado. Vuelve a enlazar el móvil.");
            if(status<200 || status>=300)throw new IOException("El servidor respondió "+status);
            try(InputStream in=conn.getInputStream();ByteArrayOutputStream out=new ByteArrayOutputStream()){
                byte[] buf=new byte[8192];int n;
                while((n=in.read(buf))!=-1){if(out.size()+n>4000000)throw new IOException("Respuesta demasiado grande");out.write(buf,0,n);}
                return new JSONObject(out.toString("UTF-8"));
            }
        }finally{conn.disconnect();}
    }

    static synchronized void pair(Context c,String address,String code) throws Exception {
        String server=base(address);
        JSONObject result=request(server+"/api/movil/enlazar",null,new JSONObject().put("code",code.trim()));
        String key=result.getString("token");long cursor=result.getLong("cursor");
        disconnect(c);
        prefs(c).edit().putString("base",server).putString("key",key).putLong("cursor",cursor).commit();
        c.getSharedPreferences("app",0).edit().putString("web",server).apply();
        JobInfo job=new JobInfo.Builder(JOB,new ComponentName(c,Avisos.class)).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(15*60*1000L).setPersisted(true).build();
        if(c.getSystemService(JobScheduler.class).schedule(job)!=JobScheduler.RESULT_SUCCESS)throw new IOException("Android rechazó la programación");
        sync(c);
    }

    static synchronized void disconnect(Context c) throws JSONException {
        c.getSystemService(JobScheduler.class).cancel(JOB);
        Recordatorio.replace(c,new JSONArray());
        prefs(c).edit().clear().commit();
    }

    static void uploaded(Context c) throws Exception {
        SharedPreferences p=prefs(c);
        String key=p.getString("key","");
        if(!key.isEmpty())request(base(p.getString("base",""))+"/api/movil/subida",key,new JSONObject());
    }

    static void channels(Context c){
        NotificationManager m=c.getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel(CHANNEL,"Resúmenes",NotificationManager.IMPORTANCE_DEFAULT));
        m.createNotificationChannel(new NotificationChannel(REMINDERS,"Recordatorios de tareas",NotificationManager.IMPORTANCE_HIGH));
    }
    static boolean notify(Context c,String channel,String tag,String title,String body,String path){
        channels(c);
        NotificationManager manager=c.getSystemService(NotificationManager.class);
        if(!manager.areNotificationsEnabled() || manager.getNotificationChannel(channel).getImportance()==NotificationManager.IMPORTANCE_NONE)
            return false;
        String server=prefs(c).getString("base","");
        if(server.isEmpty())return false;
        Intent open=new Intent(Intent.ACTION_VIEW,Uri.parse(base(server)+path));
        PendingIntent tap=PendingIntent.getActivity(c,0,open,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification n=new Notification.Builder(c,channel).setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title).setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body))
                .setContentIntent(tap).setVisibility(Notification.VISIBILITY_PRIVATE).setOnlyAlertOnce(true).setAutoCancel(true).build();
        manager.notify(tag,1,n);return true;
    }

    static synchronized void sync(Context c) throws Exception {
        SharedPreferences p=prefs(c);String key=p.getString("key","");
        if(key.isEmpty())return;
        try{
            for(int page=0;page<20;page++){
                JSONObject feed=request(base(p.getString("base",""))+"/api/movil/avisos?desde="+p.getLong("cursor",0),key,null);
                Recordatorio.replace(c,feed.getJSONArray("reminders"));
                JSONArray events=feed.getJSONArray("events");
                for(int i=0;i<events.length();i++){
                    JSONObject e=events.getJSONObject(i);
                    if(!notify(c,CHANNEL,"resumen-"+e.getLong("id"),e.getString("title"),e.getString("text"),e.getString("path")))return;
                    p.edit().putLong("cursor",e.getLong("id")).commit();
                }
                if(!feed.optBoolean("more") || events.length()==0 || Thread.currentThread().isInterrupted())break;
            }
        }catch(SecurityException ex){disconnect(c);throw ex;}
    }

    public boolean onStartJob(JobParameters params){
        active=new Thread(()->{
            boolean retry=false;
            try{sync(this);}catch(Exception e){retry=true;}
            jobFinished(params,retry);
        });
        active.start();return true;
    }
    public boolean onStopJob(JobParameters params){if(active!=null)active.interrupt();return true;}
}
