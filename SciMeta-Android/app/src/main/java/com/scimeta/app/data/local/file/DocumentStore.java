package com.scimeta.app.data.local.file;

import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/**
 * Құжаттарды тұрақты сақтау: filesDir/documents/{id}.{ext}
 * SAF Uri-ден көшіру, өлшемін алу, жою, PDF үшін descriptor ашу.
 */
public final class DocumentStore {

    private static final String DIR = "documents";

    private final Context app;

    public DocumentStore(Context context) {
        this.app = context.getApplicationContext();
    }

    public File dir() {
        File d = new File(app.getFilesDir(), DIR);
        if (!d.exists()) d.mkdirs();
        return d;
    }

    /** SAF дереккөзінің көрсетілген аты. */
    public String displayName(Uri uri) {
        try (Cursor c = app.getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0 && !c.isNull(idx)) return c.getString(idx);
            }
        } catch (Exception ignored) { }
        return "document.txt";
    }

    public long displaySize(Uri uri) {
        try (Cursor c = app.getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.SIZE);
                if (idx >= 0 && !c.isNull(idx)) return c.getLong(idx);
            }
        } catch (Exception ignored) { }
        return 0L;
    }

    /** Uri-ді тұрақты файлға көшіру. Қайтарады: жаңа файл. */
    public File save(Uri uri, String displayName, String id) throws IOException {
        String ext = extensionOf(displayName);
        File out = new File(dir(), safeId(id) + "." + ext);
        try (InputStream in = app.getContentResolver().openInputStream(uri);
             OutputStream os = new FileOutputStream(out)) {
            if (in == null) throw new IOException("input stream is null");
            byte[] buf = new byte[64 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
            os.flush();
        }
        return out;
    }

    @Nullable
    public File find(String path) {
        if (path == null || path.trim().isEmpty()) return null;
        File f = new File(path);
        return f.exists() && f.isFile() ? f : null;
    }

    @Nullable
    public ParcelFileDescriptor openDescriptor(String path) {
        File f = find(path);
        if (f == null) return null;
        try {
            return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
        } catch (IOException e) {
            return null;
        }
    }

    public boolean delete(String path) {
        File f = path == null ? null : new File(path);
        return f != null && f.exists() && f.delete();
    }

    public void deleteAll() {
        File[] files = dir().listFiles();
        if (files == null) return;
        for (File f : files) {
            if (f.isFile() && !f.delete()) f.deleteOnExit();
        }
    }

    /** Мәтіндік құжатты оқу (қысқа файлдар үшін). */
    @Nullable
    public String readText(String path, int maxChars) {
        File f = find(path);
        if (f == null) return null;
        StringBuilder sb = new StringBuilder();
        try (InputStream in = new java.io.FileInputStream(f)) {
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0 && sb.length() < maxChars) {
                sb.append(new String(buf, 0, n, StandardCharsets.UTF_8));
            }
        } catch (IOException e) {
            return null;
        }
        return sb.length() > maxChars ? sb.substring(0, maxChars) : sb.toString();
    }

    public long totalBytes() {
        File[] files = dir().listFiles();
        long sum = 0;
        if (files != null) for (File f : files) if (f.isFile()) sum += f.length();
        return sum;
    }

    @NonNull
    public static String extensionOf(String name) {
        if (name == null) return "txt";
        int i = name.lastIndexOf('.');
        if (i < 0 || i == name.length() - 1) return "txt";
        String ext = name.substring(i + 1).toLowerCase(Locale.US);
        switch (ext) {
            case "pdf":
            case "docx":
            case "doc":
            case "txt":
            case "md":
            case "rst":
                return ext;
            default:
                return "txt";
        }
    }

    public static String mimeOf(String nameOrPath) {
        String ext = extensionOf(nameOrPath);
        switch (ext) {
            case "pdf":
                return "application/pdf";
            case "docx":
                return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            case "doc":
                return "application/msword";
            case "md":
                return "text/markdown";
            default:
                return "text/plain";
        }
    }

    private static String safeId(String id) {
        return id == null ? "doc" : id.replaceAll("[^A-Za-z0-9_-]", "_");
    }
}