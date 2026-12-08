package es.semem.publica;

import android.app.*;
import android.content.Context;
import android.os.Bundle;
import android.service.notification.StatusBarNotification;
import android.util.Base64;
import org.json.JSONArray;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.*;
import java.security.KeyStore;
import java.security.cert.CertificateFactory;
import java.util.Collections;
import java.util.List;
import javax.net.ssl.*;

public final class EnsayoAvisos extends Instrumentation {
    private Bundle input;
    public void onCreate(Bundle args){super.onCreate(args);input=args;start();}
    public void onStart(){
        Bundle result=new Bundle();
        try{
            Context c=getTargetContext();
            // The test process trusts only its ephemeral CA and routes the fixture through
            // the emulator's gateway. The production APK uses Android's default TLS trust.
            byte[] cert=Base64.decode(input.getString("cert"),Base64.DEFAULT);
            KeyStore keys=KeyStore.getInstance(KeyStore.getDefaultType());
            keys.load(null,null);
            keys.setCertificateEntry("fixture",CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(cert)));
            TrustManagerFactory tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
            tm.init(keys);SSLContext ssl=SSLContext.getInstance("TLS");ssl.init(null,tm.getTrustManagers(),null);
            HttpsURLConnection.setDefaultSSLSocketFactory(ssl.getSocketFactory());
            int port=Integer.parseInt(input.getString("proxy"));
            ProxySelector.setDefault(new ProxySelector(){
                public List<Proxy> select(URI uri){return Collections.singletonList(new Proxy(Proxy.Type.HTTP,new InetSocketAddress("10.0.2.2",port)));}
                public void connectFailed(URI uri,SocketAddress addr,IOException ex){}
            });
            c.getSystemService(NotificationManager.class).cancelAll();
            Avisos.pair(c,"https://demo.prueba.ts.net:8443",input.getString("code"));
            Avisos.uploaded(c);
            boolean summary=false,alarm=false;
            String summaryTag=null; long summaryTime=0;
            NotificationManager m=c.getSystemService(NotificationManager.class);
            long limit=android.os.SystemClock.elapsedRealtime()+45000;
            while(android.os.SystemClock.elapsedRealtime()<limit && !(summary && alarm)){
                for(StatusBarNotification n:m.getActiveNotifications()){
                    if(n.getTag()!=null && n.getTag().startsWith("resumen-") && n.getNotification().extras.getCharSequence(Notification.EXTRA_TEXT,"").toString().contains("Resumen ficticio para el emulador")){
                        summary=true;summaryTag=n.getTag();summaryTime=n.getPostTime();
                    }
                    if(n.getTag()!=null && n.getTag().startsWith("tarea-"))
                        alarm=n.getNotification().extras.getCharSequence(Notification.EXTRA_TEXT,"").toString().contains("ficticia");
                }
                Thread.sleep(250);
            }
            if(!summary || !alarm)throw new AssertionError("resumen="+summary+", alarma="+alarm);
            long cursor=Avisos.prefs(c).getLong("cursor",0);
            Avisos.sync(c);
            if(cursor<Long.parseLong(summaryTag.substring(7)) || cursor>Avisos.prefs(c).getLong("cursor",0))throw new AssertionError("Cursor incoherente");
            boolean unchanged=false;
            for(StatusBarNotification n:m.getActiveNotifications())if(summaryTag.equals(n.getTag()) && n.getPostTime()==summaryTime)unchanged=true;
            if(!unchanged)throw new AssertionError("Resumen publicado dos veces");
            if(c.getSystemService(android.app.job.JobScheduler.class).getPendingJob(Avisos.JOB)==null)
                throw new AssertionError("Sin revisión periódica");
            result.putString("resultado","OK: resumen y alarma publicados por Android, cursor estable, trabajo persistente");
            finish(Activity.RESULT_OK,result);
        }catch(Throwable failure){
            result.putString("fallo",android.util.Log.getStackTraceString(failure));finish(Activity.RESULT_CANCELED,result);
        }
    }
}
