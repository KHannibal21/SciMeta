package com.scimeta.app.data.local.file;

import android.util.Xml;

import org.xmlpull.v1.XmlPullParser;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * DOCX-тен таза мәтін алу (кітапханасыз).
 *
 * DOCX = ZIP, ішінде word/document.xml.
 * <w:t> — мәтін, <w:p> — абзац, <w:tab>/<w:br> — тыныс,
 * <w:tc>/<w:tr> — кесте ұяшығы/жолы.
 *
 * Пішімдеу (қаріп, түс, сурет) жоғалады — тек оқуға арналған.
 * Ескі .doc (бинарлы) қолдау көрсетілмейді → null.
 */
public final class DocxReader {

    private static final String MAIN_PART = "word/document.xml";

    private DocxReader() { }

    /** @return мәтін, немесе null егер оқу мүмкін болмаса */
    public static String read(File file, int maxChars) {
        if (file == null || !file.isFile() || file.length() == 0) return null;
        try {
            return read(new FileInputStream(file), maxChars);
        } catch (Exception ignored) {
            return null;
        }
    }

    public static String read(InputStream inputStream, int maxChars) {
        if (inputStream == null) return null;
        int limit = Math.max(1000, maxChars);
        try (ZipInputStream zip = new ZipInputStream(new BufferedInputStream(inputStream))) {
            ZipEntry entry;
            while ((entry = zip.getNextEntry()) != null) {
                if (MAIN_PART.equals(entry.getName())) {
                    String text = parse(zip, limit);
                    return normalize(text);
                }
            }
        } catch (Exception ignored) {
            return null;
        }
        return null;
    }

    private static String parse(InputStream in, int limit) throws Exception {
        XmlPullParser parser = Xml.newPullParser();
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_NAMESPACES, false);
        parser.setInput(in, "UTF-8");

        StringBuilder out = new StringBuilder();
        int event = parser.getEventType();

        while (event != XmlPullParser.END_DOCUMENT && out.length() < limit) {
            String tag = local(parser.getName());

            if (event == XmlPullParser.START_TAG) {
                if ("t".equals(tag)) {
                    try {
                        String text = parser.nextText();
                        if (text != null) out.append(text);
                    } catch (Exception ignored) {
                        // күрделі ішкі құрылым — өткізіп жібереміз
                    }
                    event = parser.next();
                    continue;
                }
                if ("tab".equals(tag)) out.append('\t');
                else if ("br".equals(tag) || "cr".equals(tag)) out.append('\n');
            } else if (event == XmlPullParser.END_TAG) {
                if ("p".equals(tag)) out.append('\n');
                else if ("tc".equals(tag)) out.append('\t');
                else if ("tr".equals(tag)) out.append('\n');
            }

            event = parser.next();
        }
        return out.toString();
    }

    /** "w:t" → "t" */
    private static String local(String name) {
        if (name == null) return "";
        int colon = name.indexOf(':');
        return colon < 0 ? name : name.substring(colon + 1);
    }

    private static String normalize(String raw) {
        if (raw == null) return null;
        String text = raw.replace("\r\n", "\n").replace('\r', '\n');
        text = text.replaceAll("[ \\t]+\\n", "\n");
        text = text.replaceAll("\\n{3,}", "\n\n");
        text = text.trim();
        return text.isEmpty() ? null : text;
    }
}
