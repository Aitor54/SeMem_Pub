package es.semem.publica;

import android.content.*;
import android.database.*;
import android.database.sqlite.*;
import android.app.KeyguardManager;
import android.os.PowerManager;
import java.text.DateFormat;
import java.util.Date;
import java.util.ArrayList;
import java.util.List;

final class Registro extends SQLiteOpenHelper {
    final Context ctx;
    Registro(Context ctx) {super(ctx,"subidas.db",null,2); this.ctx=ctx;}
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE eventos(fecha INTEGER, mensaje TEXT)");
        db.execSQL("CREATE TABLE archivos(clave TEXT PRIMARY KEY, destino TEXT NOT NULL, completo INTEGER NOT NULL DEFAULT 0)");
        crearAvisos(db);
    }
    private void crearAvisos(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE avisados(destino TEXT PRIMARY KEY, version TEXT NOT NULL)");
    }
    public void onUpgrade(SQLiteDatabase db,int before,int after) {
        if(before==1 && after==2) crearAvisos(db);
        else throw new IllegalStateException("Versión de registro incompatible");
    }
    List<String> pendientesAviso() {
        List<String> out=new ArrayList<>();
        String query="SELECT DISTINCT destino FROM archivos WHERE completo=1 AND clave LIKE 'archivo/%' "
            +"AND NOT EXISTS(SELECT 1 FROM avisados WHERE avisados.destino=archivos.destino) ORDER BY destino";
        try(Cursor c=getReadableDatabase().rawQuery(query,null)) {
            while(c.moveToNext()) out.add(c.getString(0));
        }
        return out;
    }
    void avisado(String id,String version,String texto) {
        SQLiteDatabase db=getWritableDatabase();
        db.beginTransaction();
        try {
            db.execSQL("INSERT OR IGNORE INTO avisados VALUES(?,?)",new Object[]{id,version});
            note(texto);
            db.setTransactionSuccessful();
        } finally {db.endTransaction();}
    }
    static boolean locked(Context c) {
        return c.getSystemService(KeyguardManager.class).isDeviceLocked() && !c.getSystemService(PowerManager.class).isInteractive();
    }
    void note(String text) {
        getWritableDatabase().execSQL("INSERT INTO eventos VALUES(?,?)",new Object[]{System.currentTimeMillis(),text});
    }
    String history() {
        StringBuilder s=new StringBuilder();
        try(Cursor c=getReadableDatabase().rawQuery("SELECT fecha,mensaje FROM eventos ORDER BY rowid DESC LIMIT 100",null)) {
            while(c.moveToNext()) s.append(DateFormat.getDateTimeInstance(DateFormat.SHORT,DateFormat.MEDIUM).format(new Date(c.getLong(0)))).append("   ").append(c.getString(1)).append("\n\n");
        }
        return s.length()>0?s.toString():"Aún no hay subidas.";
    }
    String remote(String key) {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT destino FROM archivos WHERE clave=?",new String[]{key})) {return c.moveToFirst()?c.getString(0):null;}
    }
    boolean done(String key) {
        try(Cursor c=getReadableDatabase().rawQuery("SELECT completo FROM archivos WHERE clave=?",new String[]{key})) {return c.moveToFirst() && c.getInt(0)==1;}
    }
    void reserve(String key,String id) {
        getWritableDatabase().execSQL("INSERT OR IGNORE INTO archivos(clave,destino) VALUES(?,?)",new Object[]{key,id});
    }
    void complete(String key) {
        getWritableDatabase().execSQL("UPDATE archivos SET completo=1 WHERE clave=?",new Object[]{key});
    }
}
