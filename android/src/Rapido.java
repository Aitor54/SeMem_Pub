package es.semem.publica;

import android.app.*;
import android.content.*;
import android.os.IBinder;

public final class Rapido extends Service {
    private volatile boolean running;
    private Thread worker;
    public IBinder onBind(Intent intent){return null;}
    public int onStartCommand(Intent intent,int flags,int id){
        NotificationManager m=getSystemService(NotificationManager.class);
        m.createNotificationChannel(new NotificationChannel("conexion","Conexión privada activa",NotificationManager.IMPORTANCE_LOW));
        startForeground(29,new Notification.Builder(this,"conexion").setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("Segunda Memoria").setContentText("Recibiendo cambios del servidor privado").build());
        if(!running){
            running=true;
            worker=new Thread(()->{
                while(running){
                    if(Avisos.prefs(this).getString("key","").isEmpty()){stopSelf();return;}
                    try{Avisos.sync(this);}catch(Exception ignored){}
                    try{Thread.sleep(15000);}catch(InterruptedException stopped){return;}
                }
            });
            worker.start();
        }
        return START_NOT_STICKY;
    }
    public void onDestroy(){running=false;if(worker!=null)worker.interrupt();super.onDestroy();}
}
