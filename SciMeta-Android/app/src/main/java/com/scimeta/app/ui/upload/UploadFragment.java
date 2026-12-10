package com.scimeta.app.ui.upload;

import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Toast;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.chip.Chip;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.data.HeuristicClassifier;
import com.scimeta.app.data.PublicationRepository;
import com.scimeta.app.data.local.file.DocxReader;
import com.scimeta.app.databinding.FragmentUploadBinding;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.main.MainActivity;
import com.scimeta.app.ui.main.MainViewModel;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.List;
import java.util.Map;
import com.scimeta.app.ui.upload.PostUploadFlow;

/** Құжат жүктеу: SAF → нақты прогресс → сервер немесе offline кезек. */
public class UploadFragment extends Fragment {

    private FragmentUploadBinding b;
    private MainViewModel vm;
    private ActivityResultLauncher<String[]> picker;

    private Uri pickedUri;
    private String pickedName = "";
    private long pickedSize;
    private int pageCount;
    private HeuristicClassifier.Result prediction;

    @Override
    public void onCreate(@Nullable Bundle s) {
        super.onCreate(s);
        picker = registerForActivityResult(new ActivityResultContracts.OpenDocument(), uri -> {
            if (uri != null) handlePicked(uri);
        });
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c, @Nullable Bundle s) {
        b = FragmentUploadBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireActivity()).get(MainViewModel.class);
        b.header.headerEyebrow.setText(R.string.nav_upload);
        b.header.headerTitle.setText(R.string.up_title);
        b.header.headerSubtitle.setText(R.string.up_subtitle);
        b.inYear.setText(String.valueOf(Calendar.getInstance().get(Calendar.YEAR)));

        b.btnPick.setOnClickListener(v -> picker.launch(new String[]{
                "application/pdf", "text/plain", "text/markdown",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/msword", "*/*"}));

        b.btnRun.setOnClickListener(v -> run());
    }

    private void handlePicked(Uri uri) {
        String name = queryName(uri);
        long size = querySize(uri);
        String ext = Util.extension(name);

        if (!AppConfig.SUPPORTED_EXT.contains(ext)) {
            toast(getString(R.string.up_err_type));
            return;
        }
        if (size > AppConfig.MAX_FILE_BYTES) {
            toast(getString(R.string.up_err_size));
            return;
        }

        pickedUri = uri;
        pickedName = name;
        pickedSize = size;
        pageCount = 0;

        b.fileName.setText(name);
        b.fileMeta.setText(getString(R.string.up_size, Util.kb(size)));
        b.btnPick.setText(R.string.up_replace);
        if (value(b.inTitle).isEmpty()) {
            b.inTitle.setText(Util.stripExtension(name).replace('_', ' ').replace('-', ' '));
        }

        b.progress.setVisibility(View.VISIBLE);
        b.progress.setIndeterminate(true);
        b.progressPercent.setText("");

        com.scimeta.app.core.util.AppExecutors.io(() -> {
            String text = "";
            int pages = 0;
            if ("txt".equals(ext) || "md".equals(ext) || "text".equals(ext) || "rst".equals(ext)) {
                text = readText(uri);
            } else if ("docx".equals(ext) || "doc".equals(ext)) {
                text = readDocx(uri);
            } else if ("pdf".equals(ext)) {
                pages = readPdfPages(uri);
            }
            final String fText = text;
            final int fPages = pages;
            com.scimeta.app.core.util.AppExecutors.main(() -> {
                if (b == null) return;
                pageCount = fPages;
                b.progress.setVisibility(View.GONE);
                String meta = getString(R.string.up_size, Util.kb(pickedSize));
                if (fPages > 0) meta += " · " + getString(R.string.up_pages, fPages);
                b.fileMeta.setText(meta);
                if (!fText.isEmpty()) {
                    String[] lines = fText.split("\n+");
                    if (value(b.inTitle).isEmpty() && lines.length > 0) {
                        String line = lines[0].trim();
                        if (line.length() > 5 && line.length() < 200) {
                            b.inTitle.setText(line);
                        }
                    }
                    if (value(b.inAbstract).isEmpty()) {
                        b.inAbstract.setText(fText.length() > 1600 ? fText.substring(0, 1600) : fText);
                    }
                }
                preview();
            });
        });
    }

    private void preview() {
        String title = value(b.inTitle);
        String abs = value(b.inAbstract);
        if (title.isEmpty() && abs.isEmpty()) {
            b.predictionCard.setVisibility(View.GONE);
            return;
        }
        prediction = HeuristicClassifier.classify(title, abs, "");
        int color = ContextCompat.getColor(requireContext(), AppConfig.colorRes(prediction.category));
        b.predictionCard.setVisibility(View.VISIBLE);
        b.predictionLabel.setText(AppConfig.labelRes(prediction.category));
        b.predictionLabel.setTextColor(color);
        b.predictionBar.setColors(color, ContextCompat.getColor(requireContext(), R.color.sm_lime_500));
        b.predictionBar.setValue((float) prediction.confidence, true);
        b.predictionHint.setText(R.string.up_prediction_hint);

        b.predictionAlts.removeAllViews();
        List<Map.Entry<String, Double>> top = new ArrayList<>(prediction.scores.entrySet());
        top.sort((x, y) -> Double.compare(y.getValue(), x.getValue()));
        for (int i = 0; i < Math.min(3, top.size()); i++) {
            Map.Entry<String, Double> e = top.get(i);
            if (e.getValue() <= 0) continue;
            Chip chip = new Chip(requireContext());
            chip.setText(getString(AppConfig.labelRes(e.getKey())) + " · " + Util.percent(e.getValue()));
            chip.setClickable(false);
            b.predictionAlts.addView(chip);
        }
    }

    private void run() {
        String title = value(b.inTitle);
        if (pickedUri == null && title.isEmpty()) {
            b.tilTitle.setError(getString(R.string.up_err_title));
            return;
        }
        if (pickedUri == null) {
            toast(getString(R.string.up_pick));
            return;
        }
        b.tilTitle.setError(null);
        preview();

        b.btnRun.setEnabled(false);
        b.btnRun.setText(R.string.up_running);
        b.progress.setVisibility(View.VISIBLE);
        b.progress.setIndeterminate(false);
        b.progress.setProgress(0);
        b.progressPercent.setText(getString(R.string.up_percent, 0));

        Integer year = null;
        try {
            year = Integer.parseInt(value(b.inYear));
        } catch (Exception ignored) {
            year = Calendar.getInstance().get(Calendar.YEAR);
        }

        vm.upload(pickedUri, pickedName, title, value(b.inAuthors), value(b.inAbstract),
                year, pageCount, new PublicationRepository.UploadListener() {
                    @Override
                    public void onProgress(int percent) {
                        if (b == null) return;
                        b.progress.setProgress(percent);
                        b.progressPercent.setText(getString(R.string.up_percent, percent));
                    }

                    @Override
                    public void onDone(Publication publication, boolean fromServer) {
                        if (b == null) return;
                        b.progress.setProgress(100);
                        b.progressPercent.setText(getString(R.string.up_percent, 100));
                        b.btnRun.setEnabled(true);
                        b.btnRun.setText(R.string.up_run);
                        resetForm();

                        ((MainActivity) requireActivity())
                                .navigateTo(R.id.publicationsFragment);

                        PostUploadFlow.open(
                                (androidx.appcompat.app.AppCompatActivity) requireActivity(),
                                vm,
                                publication.id
                        );
                    }

                    @Override
                    public void onError(String message) {
                        if (b == null) return;
                        b.progress.setVisibility(View.GONE);
                        b.progressPercent.setText("");
                        b.btnRun.setEnabled(true);
                        b.btnRun.setText(R.string.up_run);
                        toast(message);
                    }
                });
    }

    private void resetForm() {
        pickedUri = null;
        pickedName = "";
        pickedSize = 0;
        pageCount = 0;
        prediction = null;
        b.inTitle.setText("");
        b.inAuthors.setText("");
        b.inAbstract.setText("");
        b.inYear.setText(String.valueOf(Calendar.getInstance().get(Calendar.YEAR)));
        b.fileName.setText(R.string.up_subtitle);
        b.fileMeta.setText(R.string.up_hint);
        b.btnPick.setText(R.string.up_pick);
        b.predictionCard.setVisibility(View.GONE);
        b.progress.setVisibility(View.GONE);
        b.progressPercent.setText("");
    }

    private String queryName(Uri uri) {
        try (Cursor c = requireContext().getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) return c.getString(idx);
            }
        } catch (Exception ignored) { }
        return "document.txt";
    }

    private long querySize(Uri uri) {
        try (Cursor c = requireContext().getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.SIZE);
                if (idx >= 0 && !c.isNull(idx)) return c.getLong(idx);
            }
        } catch (Exception ignored) { }
        return 0;
    }

    private String readText(Uri uri) {
        StringBuilder sb = new StringBuilder();
        try (InputStream is = requireContext().getContentResolver().openInputStream(uri)) {
            if (is == null) return "";
            BufferedReader reader = new BufferedReader(
                    new InputStreamReader(is, StandardCharsets.UTF_8));
            String line;
            int total = 0;
            while ((line = reader.readLine()) != null && total < 20000) {
                sb.append(line).append('\n');
                total += line.length();
            }
        } catch (Exception e) {
            com.scimeta.app.core.util.AppExecutors.main(
                    () -> toast(getString(R.string.up_err_read)));
        }
        return sb.toString().trim();
    }

    private String readDocx(Uri uri) {
        try (InputStream is = requireContext().getContentResolver().openInputStream(uri)) {
            if (is == null) return "";
            String text = DocxReader.read(is, 20000);
            return text == null ? "" : text;
        } catch (Exception e) {
            return "";
        }
    }

    private int readPdfPages(Uri uri) {
        try (android.os.ParcelFileDescriptor pfd =
                     requireContext().getContentResolver().openFileDescriptor(uri, "r")) {
            if (pfd == null) return 0;
            try (android.graphics.pdf.PdfRenderer renderer =
                         new android.graphics.pdf.PdfRenderer(pfd)) {
                return renderer.getPageCount();
            }
        } catch (Exception e) {
            return 0;
        }
    }

    private String value(com.google.android.material.textfield.TextInputEditText e) {
        return e.getText() == null ? "" : e.getText().toString().trim();
    }

    private void toast(String msg) {
        Toast.makeText(requireContext(), msg, Toast.LENGTH_SHORT).show();
    }

    @Override
    public void onDestroyView() {
        super.onDestroyView();
        b = null;
    }
}