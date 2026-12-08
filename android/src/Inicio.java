package es.semem.publica;

import android.accounts.*;
import android.app.*;
import android.app.job.JobScheduler;
import android.content.*;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.provider.DocumentsContract;
import android.view.*;
import android.widget.*;
import java.util.ArrayList;

public final class Inicio extends Activity {
    static final int CARPETA=1,CUENTA=2,NOTIFICACIONES=3;
    final Handler timer=new Handler(Looper.getMainLooper());
    SharedPreferences p;
    Registro registro;
    TextView estado,historial;
    Button auto,prueba;

    int dp(int n){return Math.round(getResources().getDisplayMetrics().density*n);}
    TextView label(LinearLayout col,String text,int size){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(Color.rgb(26,41,52));
        v.setPadding(0,dp(8),0,dp(5));col.addView(v);return v;
    }
    Button button(LinearLayout col,String text,View.OnClickListener action){
        Button b=new Button(this);b.setText(text);b.setAllCaps(false);b.setOnClickListener(action);col.addView(b);return b;
    }
    @Override public void onCreate(Bundle b){
        super.onCreate(b);p=getSharedPreferences("app",0);registro=new Registro(this);
        ScrollView scroll=new ScrollView(this);scroll.setFitsSystemWindows(true);setContentView(scroll);
        LinearLayout col=new LinearLayout(this);col.setOrientation(1);col.setPadding(dp(20),dp(26),dp(20),dp(20));scroll.addView(col);
        label(col,"SeMem Pública",29);
        EditText direccion=new EditText(this);
        direccion.setSingleLine(true);
        direccion.setHint("https://equipo.red.ts.net:8443");
        direccion.setText(p.getString("web",""));
        col.addView(direccion);
        button(col,"Abrir mi web privada",v->{
            Uri u=Uri.parse(direccion.getText().toString().trim());
            if(!"https".equals(u.getScheme()) || u.getHost()==null || !u.getHost().endsWith(".ts.net") || u.getPort()!=8443 || u.getUserInfo()!=null){
                say("Introduce la dirección HTTPS que muestra el asistente de Windows.");return;
            }
            p.edit().putString("web",u.toString()).apply();
            startActivity(new Intent(Intent.ACTION_VIEW,u));
        });
        button(col,"Activar avisos y recordatorios",v->{
            if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                    !=android.content.pm.PackageManager.PERMISSION_GRANTED)
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS},NOTIFICACIONES);
            EditText code=new EditText(this);
            code.setSingleLine(true);code.setHint("Código de la web · Avisos móviles");
            new AlertDialog.Builder(this).setTitle("Enlazar este móvil").setView(code)
                .setNegativeButton("Cancelar",null).setPositiveButton("Enlazar",(dialog,which)->{
                    String url=direccion.getText().toString(),value=code.getText().toString();
                    background(()->{Avisos.pair(this,url,value);runOnUiThread(()->say("Avisos móviles activados."));});
                }).show();
        });
        button(col,"Activar recepción rápida",v->startForegroundService(new Intent(this,Rapido.class)));
        button(col,"Detener recepción rápida",v->stopService(new Intent(this,Rapido.class)));
        button(col,"Comprobar avisos ahora",v->{
            if(!Avisos.prefs(this).contains("key")){say("Enlaza primero el móvil desde Activar avisos.");return;}
            background(()->{Avisos.sync(this);runOnUiThread(()->say("Avisos y recordatorios sincronizados."));});
        });
        if(Build.VERSION.SDK_INT>=31)button(col,"Permitir alarmas exactas",v->{
            if(!getSystemService(AlarmManager.class).canScheduleExactAlarms())
                startActivity(new Intent(android.provider.Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,Uri.parse("package:"+getPackageName())));
            else say("Las alarmas exactas están permitidas.");
        });
        estado=label(col,"",15);
        button(col,"Elegir carpeta de llamadas",v->{
            Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
            i.putExtra(DocumentsContract.EXTRA_INITIAL_URI,DocumentsContract.buildDocumentUri("com.android.externalstorage.documents","primary:MIUI/sound_recorder/call_rec"));
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
            startActivityForResult(i,CARPETA);
        });
        button(col,"Conectar Google Drive",v->{
            Intent pick=AccountManager.newChooseAccountIntent(null,null,new String[]{"com.google"},"Selecciona tu Drive de destino",null,null,null);
            startActivityForResult(pick,CUENTA);
        });
        button(col,"Conectar PLAUD",v->background(()->{
            Uri u=new Plaud(this).begin();runOnUiThread(()->startActivity(new Intent(Intent.ACTION_VIEW,u)));
        }));
        prueba=button(col,"Probar con la pantalla bloqueada",v->{
            if(!ready()){say("Selecciona la carpeta de llamadas y conecta Google Drive.");return;}
            if(registro.done("prueba/Llamada") && (!getSharedPreferences("plaud",0).contains("refresh") || registro.done("prueba/PLAUD"))){say("Las subidas de prueba ya están verificadas.");return;}
            new AlertDialog.Builder(this).setTitle("Prueba con pantalla bloqueada")
              .setMessage("Se subirán la última llamada disponible y, si has conectado PLAUD, una grabación reciente al Drive seleccionado, dentro de «SeMem_Pub - Prueba». Bloquea el teléfono después de programar la prueba.")
              .setNegativeButton("Volver",null).setPositiveButton("Programar",(a,b2)->{
                  p.edit().putBoolean("prueba",true).commit();
                  try {
                      Trabajo.schedule(this,true);
                      say("Prueba programada. Bloquea el teléfono en los próximos tres minutos.");
                  } catch(RuntimeException e) {
                      p.edit().putBoolean("prueba",false).commit();
                      say("No se pudo programar la prueba · "+Net.safe(e));
                  }
              }).show();
        });
        auto=button(col,"Activar subidas nuevas",v->{
            if(p.getBoolean("automatico",false)){
                p.edit().putBoolean("automatico",false).commit();
                getSystemService(JobScheduler.class).cancel(Trabajo.PERIODIC);say("Subidas automáticas pausadas.");return;
            }
            if(!ready()){say("Selecciona la carpeta de llamadas y conecta Google Drive.");return;}
            new AlertDialog.Builder(this).setTitle("Subir nuevas grabaciones")
              .setMessage("Desde la primera activación se guardarán los nuevos audios en «SeMem_Pub - Audios» de tu Drive. Android programará las revisiones según la red y la batería.")
              .setNegativeButton("Volver",null).setPositiveButton("Activar",(a,b2)->{
                  Trabajo.schedule(this,false);
                  p.edit().putBoolean("automatico",true).putLong("desde",p.getLong("desde",System.currentTimeMillis())).commit();say("Subidas nuevas activadas.");
              }).show();
        });
        label(col,"Historial de subidas y problemas",21);historial=label(col,"",14);historial.setTextIsSelectable(true);
        callback(getIntent());refresh();
    }
    boolean ready(){return p.contains("tree") && p.contains("cuenta");}
    interface Action {void run() throws Exception;}
    void background(Action action){
        new Thread(()->{try{action.run();}catch(Exception e){runOnUiThread(()->say("Problema · "+Net.safe(e)));}}).start();
    }
    void say(String text){registro.note(text);refresh();Toast.makeText(this,text,Toast.LENGTH_LONG).show();}
    void refresh(){
        estado.setText("Llamadas · "+(p.contains("tree")?"carpeta autorizada":"pendiente de permiso")+"\nDrive · "+p.getString("cuenta","pendiente de autorización")+"\nPLAUD · "+(getSharedPreferences("plaud",0).contains("refresh")?"conectado":"pendiente de autorización"));
        historial.setText(registro.history());auto.setText(p.getBoolean("automatico",false)?"Pausar subidas nuevas":"Activar subidas nuevas");
        prueba.setText(p.getBoolean("prueba",false)?"Prueba programada · volver a programar":"Probar con la pantalla bloqueada");
    }
    final Runnable tick=new Runnable(){public void run(){refresh();timer.postDelayed(this,3000);}};
    @Override public void onResume(){super.onResume();timer.post(tick);}
    @Override public void onPause(){timer.removeCallbacks(tick);super.onPause();}
    @Override public void onNewIntent(Intent i){super.onNewIntent(i);setIntent(i);callback(i);}
    void callback(Intent i){
        Uri u=i.getData();
        if(u==null || !Plaud.BACK.equals(u.buildUpon().clearQuery().fragment(null).build().toString())) return;
        i.setData(null);
        background(()->{new Plaud(this).finish(u);runOnUiThread(()->say("Cuenta PLAUD autorizada."));});
    }
    @Override public void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(result!=RESULT_OK || data==null) return;
        if(request==CARPETA){
            Uri uri=data.getData();
            if(uri==null || !DocumentsContract.isTreeUri(uri)){
                say("Elige MIUI/sound_recorder/call_rec del almacenamiento interno.");return;
            }
            try{
                getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
                p.edit().putString("tree",uri.toString()).commit();say("Carpeta de llamadas autorizada.");
            }catch(SecurityException e){say("Android no concedió acceso permanente a la carpeta.");}
        }else if(request==CUENTA){
            String name=data.getStringExtra(AccountManager.KEY_ACCOUNT_NAME);
            if(name==null)return;
            if(p.contains("cuenta") && !name.equals(p.getString("cuenta",""))){say("Utiliza la cuenta original para conservar el registro de Drive.");return;}
            AccountManager.get(this).getAuthToken(new Account(name,"com.google"),Drive.SCOPE,null,this,future->{
                try{
                    Bundle b=future.getResult();
                    if(b.getString(AccountManager.KEY_AUTHTOKEN)==null){say("Google no concedió acceso a Drive.");return;}
                    p.edit().putString("cuenta",name).commit();say("Google Drive autorizado.");
                }catch(Exception e){say("Google Drive · "+Net.safe(e));}
            },timer);
        }
    }
}
