package es.semem.publica;

import android.app.*;
import android.content.*;
import android.net.Uri;
import android.os.Build;
import java.util.Iterator;
import org.json.*;

public final class Recordatorio extends BroadcastReceiver {
    static PendingIntent alarm(Context c,String id){
        Intent intent=new Intent(c,Recordatorio.class).setAction("es.semem.publica.RECORDAR")
                .setData(Uri.parse("semem://recordatorio/"+id));
        return PendingIntent.getBroadcast(c,0,intent,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
    }
    static JSONObject saved(Context c) throws JSONException {
        return new JSONObject(Avisos.prefs(c).getString("agenda","{}"));
    }
    static void arm(Context c,String id,JSONObject item) throws JSONException {
        long due=item.getLong("due");
        if(Avisos.prefs(c).getLong("mostrado/"+id,-1)==due)return;
        long at=Math.max(System.currentTimeMillis()+500,due*1000);
        AlarmManager m=c.getSystemService(AlarmManager.class);
        if(Build.VERSION.SDK_INT<31 || m.canScheduleExactAlarms()){
            try{m.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,alarm(c,id));return;}
            catch(SecurityException ignored){}
        }
        m.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,at,alarm(c,id));
    }
    static synchronized void replace(Context c,JSONArray items) throws JSONException {
        JSONObject old=saved(c), next=new JSONObject();
        for(int i=0;i<items.length();i++){JSONObject item=items.getJSONObject(i);next.put(String.valueOf(item.getLong("id")),item);}
        Avisos.prefs(c).edit().putString("agenda",next.toString()).commit();
        for(Iterator<String> it=old.keys();it.hasNext();){
            String id=it.next();
            if(!next.has(id)){
                c.getSystemService(AlarmManager.class).cancel(alarm(c,id));
                Avisos.prefs(c).edit().remove("mostrado/"+id).apply();
            }
        }
        for(Iterator<String> it=next.keys();it.hasNext();){String id=it.next();arm(c,id,next.getJSONObject(id));}
    }
    public void onReceive(Context c,Intent intent){
        synchronized(Recordatorio.class){
            try{
                JSONObject agenda=saved(c);
                if(intent.getData()==null){
                    for(Iterator<String> it=agenda.keys();it.hasNext();){String id=it.next();arm(c,id,agenda.getJSONObject(id));}
                    return;
                }
                String id=intent.getData().getLastPathSegment();
                JSONObject item=agenda.optJSONObject(id);
                if(item==null)return;
                long due=item.getLong("due");
                if(due*1000>System.currentTimeMillis()){arm(c,id,item);return;}
                if(Avisos.prefs(c).getLong("mostrado/"+id,-1)==due)return;
                if(Avisos.notify(c,Avisos.REMINDERS,"tarea-"+id,"Recordatorio de tarea",item.getString("title"),
                        "/tareas#tarea-"+item.getLong("task"))){
                    Avisos.prefs(c).edit().putLong("mostrado/"+id,due).commit();
                }
            }catch(JSONException ex){throw new IllegalStateException(ex);}
        }
    }
}
