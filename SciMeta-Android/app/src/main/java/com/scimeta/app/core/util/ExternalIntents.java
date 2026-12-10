package com.scimeta.app.core.util;

import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.util.Log;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import com.scimeta.app.R;
import com.scimeta.app.domain.model.Publication;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;

/**
 * Сыртқы қосымшалармен өзара әрекеттесу (Implicit Intent).
 * Барлық шақырулар resolveActivity арқылы тексеріледі —
 * қолжетімді қосымша болмаса, қауіпсіз fallback орындалады.
 */
public final class ExternalIntents {

    private static final String TAG = "SciMetaIntents";

    private ExternalIntents() { }

    // ------------------------------------------------------------------
    // Веб-сілтемелер (браузер)
    // ------------------------------------------------------------------

    /** Кез келген http(s) сілтемесін сыртқы браузерде ашу. */
    public static boolean openUrl(Context ctx, String url) {
        if (url == null || url.trim().isEmpty()) return false;
        Uri uri = Uri.parse(url.trim());
        Intent view = new Intent(Intent.ACTION_VIEW, uri);
        view.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            ctx.startActivity(view);
            Log.i(TAG, "ACTION_VIEW → " + url);
            return true;
        } catch (ActivityNotFoundException e) {
            Log.w(TAG, "Браузер табылмады: " + url);
            toast(ctx, R.string.external_no_browser);
            return false;
        }
    }

    /** DOI идентификаторын doi.org арқылы ашу. */
    public static boolean openDoi(Context ctx, String doi) {
        if (doi == null || doi.trim().isEmpty()) return false;
        String clean = doi.trim().replaceFirst("(?i)^https?://(dx\\.)?doi\\.org/", "");
        return openUrl(ctx, "https://doi.org/" + clean);
    }

    /** DOI жоқ болса — тақырып бойынша ғылыми іздеу. */
    public static boolean openScholar(Context ctx, String title) {
        if (title == null || title.trim().isEmpty()) return false;
        String q = Uri.encode(title.trim());
        return openUrl(ctx, "https://scholar.google.com/scholar?q=" + q);
    }

    // ------------------------------------------------------------------
    // Жүйелік деректер алмасу (ACTION_SEND)
    // ------------------------------------------------------------------

    /** Мәтінді сыртқы қосымшаға жіберу (мессенджер, пошта, заметки). */
    public static void shareText(Context ctx, String subject, String text) {
        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType("text/plain");
        send.putExtra(Intent.EXTRA_SUBJECT, subject == null ? "" : subject);
        send.putExtra(Intent.EXTRA_TEXT, text == null ? "" : text);
        try {
            ctx.startActivity(Intent.createChooser(send, ctx.getString(R.string.action_share)));
            Log.i(TAG, "ACTION_SEND (text)");
        } catch (ActivityNotFoundException e) {
            Log.w(TAG, "Бөлісу қосымшасы табылмады");
            toast(ctx, R.string.external_no_share);
        }
    }

    /**
     * Файлды FileProvider арқылы бөлісу.
     * cache/exports ішіне жазылады — file_paths.xml-де тіркелген.
     */
    public static boolean shareFile(Context ctx, String fileName, String content, String mime) {
        File dir = new File(ctx.getCacheDir(), "exports");
        if (!dir.exists() && !dir.mkdirs()) return false;
        File out = new File(dir, fileName);

        try (OutputStream os = new FileOutputStream(out)) {
            os.write(content.getBytes(StandardCharsets.UTF_8));
            os.flush();
        } catch (IOException e) {
            Log.e(TAG, "Файл жазу сәтсіз", e);
            return false;
        }

        Uri uri = FileProvider.getUriForFile(
                ctx, ctx.getPackageName() + ".fileprovider", out);

        Intent send = new Intent(Intent.ACTION_SEND);
        send.setType(mime);
        send.putExtra(Intent.EXTRA_STREAM, uri);
        send.putExtra(Intent.EXTRA_SUBJECT, fileName);
        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            ctx.startActivity(Intent.createChooser(send, ctx.getString(R.string.action_share)));
            Log.i(TAG, "ACTION_SEND (file) → " + uri);
            return true;
        } catch (ActivityNotFoundException e) {
            toast(ctx, R.string.external_no_share);
            return false;
        }
    }

    /** Публикацияны BibTeX файлы ретінде бөлісу. */
    public static boolean shareBibtexFile(Context ctx, Publication p) {
        String key = citationKey(p);
        String name = key + ".bib";
        return shareFile(ctx, name, buildBibtex(p), "application/x-bibtex");
    }

    /** Электрондық пошта қосымшасын ашу (ACTION_SENDTO, mailto). */
    public static void sendEmail(Context ctx, String subject, String body) {
        Intent email = new Intent(Intent.ACTION_SENDTO);
        email.setData(Uri.parse("mailto:"));
        email.putExtra(Intent.EXTRA_SUBJECT, subject == null ? "" : subject);
        email.putExtra(Intent.EXTRA_TEXT, body == null ? "" : body);
        try {
            ctx.startActivity(email);
            Log.i(TAG, "ACTION_SENDTO (mailto)");
        } catch (ActivityNotFoundException e) {
            Log.w(TAG, "Пошта қосымшасы табылмады");
            toast(ctx, R.string.external_no_email);
        }
    }

    // ------------------------------------------------------------------
    // Цитата құрастыру
    // ------------------------------------------------------------------

    public static String citationKey(Publication p) {
        String base = p.authors.isEmpty() ? "anon" : p.authors.get(0).split("\\s+")[0];
        base = base.replaceAll("[^A-Za-z0-9]", "");
        if (base.isEmpty()) base = "anon";
        return base + (p.year == null ? "" : p.year);
    }

    public static String buildBibtex(Publication p) {
        StringBuilder sb = new StringBuilder();
        sb.append("@article{").append(citationKey(p)).append(",\n");
        sb.append("  title = {").append(Util.safe(p.title)).append("},\n");
        if (!p.authors.isEmpty()) {
            sb.append("  author = {").append(Util.join(p.authors, " and ")).append("},\n");
        }
        if (p.year != null) sb.append("  year = {").append(p.year).append("},\n");
        if (p.doi != null) sb.append("  doi = {").append(p.doi).append("},\n");
        if (p.journal != null) sb.append("  journal = {").append(p.journal).append("},\n");
        if (!p.keywords.isEmpty()) {
            sb.append("  keywords = {").append(Util.join(p.keywords, ", ")).append("},\n");
        }
        sb.append("}\n");
        return sb.toString();
    }

    /** Оқуға ыңғайлы мәтіндік цитата (пошта/мессенджер үшін). */
    public static String buildPlainCitation(Publication p) {
        StringBuilder sb = new StringBuilder();
        sb.append(Util.safe(p.title)).append("\n");
        if (!p.authors.isEmpty()) {
            sb.append(Util.join(p.authors, ", ")).append("\n");
        }
        if (p.year != null) sb.append(p.year).append("\n");
        if (p.doi != null) sb.append("https://doi.org/").append(p.doi).append("\n");
        if (p.abstractText != null && !p.abstractText.isEmpty()) {
            String a = p.abstractText;
            sb.append("\n").append(a.length() > 600 ? a.substring(0, 600) + "…" : a);
        }
        return sb.toString();
    }

    private static void toast(Context ctx, int res) {
        Toast.makeText(ctx, res, Toast.LENGTH_SHORT).show();
    }
}