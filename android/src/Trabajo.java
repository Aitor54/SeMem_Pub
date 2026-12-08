package es.semem.publica;

import android.app.job.*;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.os.Build;
import android.os.SystemClock;
import android.content.*;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.*;
import java.time.*;
import java.util.*;
import org.json.*;

public final class Trabajo extends JobService {
    static final int PERIODIC=41, PILOT=42;
    static final Object RUN_LOCK=new Object();
    final Map<Integer,Thread> threads=new java.util.concurrent.ConcurrentHashMap<>();
    static void schedule(Context ctx,boolean pilot) {
        JobInfo.Builder b=new JobInfo.Builder(pilot?PILOT:PERIODIC,new ComponentName(ctx,Trabajo.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY);
        if(pilot && Build.VERSION.SDK_INT>=34) {
            b.setUserInitiated(true);
        } else {
            b.setPersisted(true).setBackoffCriteria(60000,JobInfo.BACKOFF_POLICY_LINEAR);
            if(pilot)b.setMinimumLatency(60000); else b.setPeriodic(15*60000L);
        }
        if(ctx.getSystemService(JobScheduler.class).schedule(b.build())!=JobScheduler.RESULT_SUCCESS) throw new IllegalStateException("Android rechazó la programación");
    }
    public boolean onStartJob(JobParameters params) {
        final boolean pilot=params.getJobId()==PILOT;
        if(Build.VERSION.SDK_INT>=34 && params.isUserInitiatedJob()) {
            String channel="prueba-subidas";
            NotificationManager nm=getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel(channel,"Transferencias de prueba",NotificationManager.IMPORTANCE_LOW));
            Notification status=new Notification.Builder(this,channel).setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentTitle("Segunda memoria").setContentText("Prueba de transferencia con el teléfono bloqueado").setOngoing(true).build();
            setNotification(params,PILOT,status,JOB_END_NOTIFICATION_POLICY_REMOVE);
        }
        Thread t=new Thread(()->{
            boolean retry=false;
            try(Registro log=new Registro(this)) {
                synchronized(RUN_LOCK) {
                    if(!active(pilot)) return;
                    if(pilot && !Registro.locked(this)) {
                        log.note("La prueba está esperando el bloqueo de la pantalla.");
                        long limit=SystemClock.elapsedRealtime()+180000;
                        while(active(true) && !Registro.locked(this) && SystemClock.elapsedRealtime()<limit) Thread.sleep(500);
                        if(!Registro.locked(this)){
                            prefs().edit().putBoolean("prueba",false).commit();
                            log.note("Prueba detenida. Pulsa Programar de nuevo cuando puedas bloquear el teléfono.");
                            return;
                        }
                    }
                    {
                        Drive drive=new Drive(this,log);
                        for(String type:new String[]{"Llamada","PLAUD"}) {
                            if(!active(pilot) || Thread.currentThread().isInterrupted()) break;
                            if(type.equals("PLAUD") && !getSharedPreferences("plaud",0).contains("refresh")) continue;
                            if(pilot && log.done("prueba/"+type))continue;
                            try { process(type,pilot,drive,log); }
                            catch(Exception e){log.note(type+" · "+Net.safe(e));retry=true;}
                        }
                        if(pilot && log.done("prueba/Llamada") && (!getSharedPreferences("plaud",0).contains("refresh") || log.done("prueba/PLAUD"))){
                            prefs().edit().putBoolean("prueba",false).commit();
                            log.note("Prueba terminada. Audios seleccionados verificados en Drive.");
                        }
                    }
                }
            } catch(Exception e) {try(Registro log=new Registro(this)){log.note("Sincronización · "+Net.safe(e));} retry=true;}
            finally {
                if(threads.remove(params.getJobId(),Thread.currentThread()))jobFinished(params,pilot && retry && active(pilot));
            }
        },"subidas-"+params.getJobId());
        threads.put(params.getJobId(),t); t.start(); return true;
    }
    public boolean onStopJob(JobParameters p) {
        Thread t=threads.remove(p.getJobId()); if(t!=null)t.interrupt();
        if(Build.VERSION.SDK_INT>=31) {
            try(Registro log=new Registro(this)){log.note("Android ha detenido la transferencia. Código de parada: "+p.getStopReason());}
        }
        return active(p.getJobId()==PILOT);
    }
    SharedPreferences prefs(){return getSharedPreferences("app",0);}
    boolean active(boolean pilot){return prefs().getBoolean(pilot?"prueba":"automatico",false);}
    static final class Audio {
        final String key,name,mime; final long time,size; final Uri uri;
        Audio(String key,String name,String mime,long time,long size,Uri uri){this.key=key;this.name=name;this.mime=mime;this.time=time;this.size=size;this.uri=uri;}
    }
    List<Audio> calls(long since,boolean pilot) throws Exception {
        Uri tree=Uri.parse(prefs().getString("tree",""));
        if(!DocumentsContract.isTreeUri(tree))throw new IOException("Selecciona la carpeta call_rec");
        Uri children=DocumentsContract.buildChildDocumentsUriUsingTree(tree,DocumentsContract.getTreeDocumentId(tree));
        String[] cols={Document.COLUMN_DOCUMENT_ID,Document.COLUMN_DISPLAY_NAME,Document.COLUMN_MIME_TYPE,Document.COLUMN_LAST_MODIFIED,Document.COLUMN_SIZE};
        List<Audio> list=new ArrayList<>();
        long cutoff=System.currentTimeMillis()-120000;
        try(Cursor c=getContentResolver().query(children,cols,null,null,null)){
            if(c==null)throw new IOException("Android no devolvió la carpeta de llamadas");
            while(c.moveToNext()){
                String name=c.getString(1),mime=c.getString(2); long time=c.getLong(3),size=c.getLong(4);
                if(size<=0 || time<since || time>cutoff || name==null || !(mime.startsWith("audio/") || name.matches("(?i).+\\.(mp3|m4a|aac|wav|amr|ogg)")))continue;
                Uri uri=DocumentsContract.buildDocumentUriUsingTree(tree,c.getString(0));
                list.add(new Audio("llamada/"+c.getString(0)+"/"+size,name,mime,time,size,uri));
            }
        }
        list.sort((a,b)->Long.compare(b.time,a.time));
        return pilot && list.size()>1?list.subList(0,1):list;
    }
    static long stamp(String s) throws Exception {
        try{return Instant.parse(s).toEpochMilli();}catch(java.time.format.DateTimeParseException e){return LocalDateTime.parse(s).toInstant(ZoneOffset.UTC).toEpochMilli();}
    }
    List<Audio> recordings(Plaud plaud,long since,boolean pilot) throws Exception {
        List<Audio> out=new ArrayList<>();
        Set<String> seen=new HashSet<>();
        for(int page=1; ;page++){
            JSONArray arr=plaud.list(page); boolean older=false;
            for(int i=0;i<arr.length();i++){
                JSONObject f=arr.getJSONObject(i);
                String id=f.getString("id"), name=f.optString("name",id);
                long time=stamp(f.getString("created_at"));
                if(time<since){older=true;continue;}
                if(!seen.add(id))throw new IOException("PLAUD repitió datos en la paginación");
                out.add(new Audio(id,name+".mp3","audio/mpeg",time,-1,null));
                if(pilot)return out;
            }
            if(arr.length()<20 || older)break;
        }
        return out;
    }
    void process(String type,boolean pilot,Drive drv,Registro log) throws Exception {
        boolean isCall=type.equals("Llamada");
        Plaud plaud=new Plaud(this);
        if(!isCall){
            if(pilot)log.note("PLAUD · conectando para consultar grabaciones.");
            plaud.connect();
        }
        long since=pilot?0:prefs().getLong("desde",Long.MAX_VALUE);
        List<Audio> files=isCall?calls(since,pilot):recordings(plaud,since,pilot);
        if(files.isEmpty() && pilot)throw new IOException("Sin grabaciones disponibles para la prueba");
        for(Audio audio:files) {
            if(!active(pilot) || Thread.currentThread().isInterrupted())throw new InterruptedIOException("Sincronización detenida");
            String key=pilot?"prueba/"+type:"archivo/"+audio.key;
            if(log.done(key))continue;
            String selected=prefs().getString("seleccion/"+key,audio.key);
            if(pilot && !selected.equals(audio.key)){
                // A new recording arrived after an interrupted trial. The trial ID belongs to the earlier file.
                Audio prior=null;
                for(Audio a:isCall?calls(0,false):recordings(plaud,0,false)) if(a.key.equals(selected)){prior=a;break;}
                if(prior==null)throw new IOException("La grabación elegida para la prueba ya no está disponible");
                audio=prior;
            }
            if(pilot)prefs().edit().putString("seleccion/"+key,audio.key).commit();
            File tmp=File.createTempFile("envio-",".tmp",getCacheDir());
            try {
                if(isCall) {
                    try(InputStream in=getContentResolver().openInputStream(audio.uri);OutputStream out=new FileOutputStream(tmp)){Net.copy(in,out);}
                    if(tmp.length()!=audio.size)throw new IOException("La llamada ha cambiado. Se reintentará.");
                } else {
                    if(pilot)log.note("PLAUD · descargando el audio seleccionado en el teléfono.");
                    plaud.download(audio.key,tmp);
                    if(pilot)log.note("PLAUD · audio recibido. Iniciando la subida a Drive.");
                }
                String folder=drv.folder(pilot?"SeMem_Pub - Prueba":"SeMem_Pub - Audios");
                if(!active(pilot) || Thread.currentThread().isInterrupted()) throw new InterruptedIOException("Sincronización detenida");
                final java.util.concurrent.atomic.AtomicBoolean woke=new java.util.concurrent.atomic.AtomicBoolean();
                BroadcastReceiver screen=new BroadcastReceiver(){public void onReceive(Context ctx,Intent i){woke.set(true);}};
                registerReceiver(screen,new IntentFilter(Intent.ACTION_SCREEN_ON));
                try {
                    boolean locked=Registro.locked(this);
                    if(pilot && !locked)throw new IOException("Esperando pantalla bloqueada");
                    JSONObject properties=Net.obj("smFuente",isCall?"llamada":"plaud","smEpochMs",Long.toString(audio.time));
                    if(!isCall && audio.key.length()<=100) properties.put("smPlaudId",audio.key);
                    drv.upload(key,(pilot?"Prueba "+type+" - ":"")+audio.name,audio.mime,tmp,folder,pilot,properties,audio.time);
                    if(!pilot)try{Avisos.uploaded(this);}catch(Exception ex){log.note("El servidor recogerá la subida en su próxima consulta.");}
                    boolean lockedThroughout=locked && Registro.locked(this) && !woke.get();
                    if(pilot && !lockedThroughout)throw new IOException("La pantalla se activó. Se repetirá la transferencia usando el mismo archivo en Drive.");
                    log.note(type+" · "+audio.name+" · "+tmp.length()+" bytes · MD5 verificado · "+(lockedThroughout?"pantalla bloqueada":"pantalla activa durante la operación")+" · ID Drive "+log.remote(key));
                } finally {unregisterReceiver(screen);}
                log.complete(key);
            } finally {tmp.delete();}
        }
    }
}
