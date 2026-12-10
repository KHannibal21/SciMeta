package com.scimeta.app.ui.detail;

import android.graphics.Bitmap;
import android.graphics.pdf.PdfRenderer;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.fragment.app.Fragment;
import androidx.lifecycle.ViewModelProvider;

import com.google.android.material.snackbar.Snackbar;
import com.scimeta.app.R;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.core.util.NetworkMonitor;
import com.scimeta.app.data.local.file.DocxReader;
import com.scimeta.app.data.local.file.DocumentStore;
import com.scimeta.app.databinding.FragmentDetailDocumentBinding;
import com.scimeta.app.domain.model.Publication;

import java.io.File;

/**
 * Құжат қойындысы: PDF бет рендері / мәтін / DOCX / файл тіркеу.
 *
 * ОФЛАЙН: файл дискіде болса — желіге тиіспейді.
 * Файл жоқ, бірақ serverId бар болса — серверден автоматты түсіреді.
 * DOCX — ZIP+XML-ден таза мәтін алынады (кітапханасыз).
 */
public class DocumentTabFragment extends Fragment {

    private static final String ARG_ID = "id";
    private static final String K_PAGE = "pdf_page";
    private static final int TEXT_LIMIT = 60_000;

    public static DocumentTabFragment create(String id) {
        DocumentTabFragment f = new DocumentTabFragment();
        Bundle b = new Bundle();
        b.putString(ARG_ID, id);
        f.setArguments(b);
        return f;
    }

    private FragmentDetailDocumentBinding b;
    private DetailViewModel vm;
    private ActivityResultLauncher<String[]> picker;

    private String path;
    private int pageIndex;
    private int pageCount;
    private Bitmap current;

    private String fetchingId;

    @Override
    public void onCreate(@Nullable Bundle s) {
        super.onCreate(s);
        if (s != null) pageIndex = s.getInt(K_PAGE, 0);
        picker = registerForActivityResult(new ActivityResultContracts.OpenDocument(),
                uri -> { if (uri != null) vm.attachDocument(uri); });
    }

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentDetailDocumentBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        vm = new ViewModelProvider(requireParentFragment()).get(DetailViewModel.class);

        b.btnAttach.setOnClickListener(v -> picker.launch(new String[]{
                "application/pdf", "text/plain", "text/markdown",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "application/msword", "*/*"}));

        b.btnPrev.setOnClickListener(v -> {
            if (pageIndex > 0) { pageIndex--; renderPage(); }
        });
        b.btnNext.setOnClickListener(v -> {
            if (pageIndex < pageCount - 1) { pageIndex++; renderPage(); }
        });

        vm.publication().observe(getViewLifecycleOwner(), p -> {
            if (p == null || b == null) return;
            bind(p);
        });
    }

    private void bind(Publication p) {
        DocumentStore store = vm.repo.documents();
        File file = (p.filePath == null || p.filePath.trim().isEmpty())
                ? null : store.find(p.filePath);

        if (file == null) {
            showMissing(p);
            return;
        }

        fetchingId = null;
        b.emptyBlock.setVisibility(View.GONE);
        b.btnAttach.setEnabled(true);
        b.btnAttach.setText(R.string.detail_replace_document);

        String newPath = file.getAbsolutePath();
        if (path != null && !path.equals(newPath)) pageIndex = 0;
        path = newPath;

        String ext = DocumentStore.extensionOf(file.getName());
        if ("pdf".equals(ext)) {
            b.pdfBlock.setVisibility(View.VISIBLE);
            b.textBlock.setVisibility(View.GONE);
            openPdf();
        } else if ("docx".equals(ext)) {
            b.pdfBlock.setVisibility(View.GONE);
            b.textBlock.setVisibility(View.VISIBLE);
            loadDocx();
        } else if ("txt".equals(ext) || "md".equals(ext) || "rst".equals(ext)) {
            b.pdfBlock.setVisibility(View.GONE);
            b.textBlock.setVisibility(View.VISIBLE);
            loadText();
        } else {
            b.pdfBlock.setVisibility(View.GONE);
            b.textBlock.setVisibility(View.VISIBLE);
            b.textContent.setText(R.string.detail_preview_unsupported);
        }
    }

    private void showMissing(Publication p) {
        b.pdfBlock.setVisibility(View.GONE);
        b.textBlock.setVisibility(View.GONE);
        b.emptyBlock.setVisibility(View.VISIBLE);
        path = null;
        pageCount = 0;

        boolean canFetch = p.serverId != null
                && NetworkMonitor.isOnline(requireContext());

        if (!canFetch) {
            fetchingId = null;
            b.btnAttach.setEnabled(true);
            b.btnAttach.setText(R.string.detail_attach_document);
            return;
        }

        b.btnAttach.setEnabled(false);
        b.btnAttach.setText(R.string.detail_downloading);

        if (p.id != null && p.id.equals(fetchingId)) return;
        fetchingId = p.id;

        vm.repo.ensureDocument(p.id, new Callback<Publication>() {
            @Override
            public void onSuccess(Publication value) {
                fetchingId = null;
                if (b == null || !isAdded()) return;
                b.btnAttach.setEnabled(true);
            }

            @Override
            public void onError(String message) {
                fetchingId = null;
                if (b == null || !isAdded()) return;
                b.btnAttach.setEnabled(true);
                b.btnAttach.setText(R.string.detail_attach_document);
                Snackbar.make(b.getRoot(), message, Snackbar.LENGTH_LONG).show();
            }
        });
    }

    private void openPdf() {
        final String localPath = path;
        AppExecutors.compute(() -> {
            int count = 0;
            try (ParcelFileDescriptor pfd = ParcelFileDescriptor.open(
                    new File(localPath), ParcelFileDescriptor.MODE_READ_ONLY);
                 PdfRenderer renderer = new PdfRenderer(pfd)) {
                count = renderer.getPageCount();
            } catch (Exception ignored) { }
            final int total = count;
            AppExecutors.main(() -> {
                if (b == null) return;
                pageCount = total;
                if (pageIndex >= total) pageIndex = Math.max(0, total - 1);
                if (total == 0) {
                    b.pageIndicator.setText(R.string.detail_pdf_failed);
                    b.btnPrev.setEnabled(false);
                    b.btnNext.setEnabled(false);
                    return;
                }
                renderPage();
            });
        });
    }

    private void renderPage() {
        if (path == null || pageCount == 0) return;
        final String localPath = path;
        final int index = pageIndex;
        final int width = Math.max(720, b.pageImage.getWidth());

        b.pageIndicator.setText(getString(R.string.detail_page_of, index + 1, pageCount));
        b.btnPrev.setEnabled(index > 0);
        b.btnNext.setEnabled(index < pageCount - 1);

        AppExecutors.compute(() -> {
            Bitmap bmp = null;
            try (ParcelFileDescriptor pfd = ParcelFileDescriptor.open(
                    new File(localPath), ParcelFileDescriptor.MODE_READ_ONLY);
                 PdfRenderer renderer = new PdfRenderer(pfd)) {
                if (index < renderer.getPageCount()) {
                    try (PdfRenderer.Page page = renderer.openPage(index)) {
                        float scale = width / (float) page.getWidth();
                        int height = Math.max(1, Math.round(page.getHeight() * scale));
                        bmp = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                        bmp.eraseColor(0xFFFFFFFF);
                        page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                    }
                }
            } catch (Exception ignored) { }
            final Bitmap result = bmp;
            AppExecutors.main(() -> {
                if (b == null) {
                    if (result != null) result.recycle();
                    return;
                }
                if (result == null) {
                    b.pageIndicator.setText(R.string.detail_pdf_failed);
                    return;
                }
                Bitmap old = current;
                current = result;
                b.pageImage.setImageBitmap(result);
                if (old != null && old != result) old.recycle();
            });
        });
    }

    private void loadText() {
        final String localPath = path;
        AppExecutors.compute(() -> {
            String text = vm.repo.documents().readText(localPath, TEXT_LIMIT);
            AppExecutors.main(() -> {
                if (b == null) return;
                b.textContent.setText(text == null || text.isEmpty()
                        ? getString(R.string.detail_preview_unsupported) : text);
            });
        });
    }

    /** DOCX: ZIP ішінен word/document.xml → таза мәтін. */
    private void loadDocx() {
        final String localPath = path;
        AppExecutors.compute(() -> {
            String text = DocxReader.read(new File(localPath), TEXT_LIMIT);
            AppExecutors.main(() -> {
                if (b == null) return;
                b.textContent.setText(text == null || text.isEmpty()
                        ? getString(R.string.detail_preview_unsupported) : text);
            });
        });
    }

    @Override
    public void onSaveInstanceState(@NonNull Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt(K_PAGE, pageIndex);
    }

    @Override
    public void onDestroyView() {
        fetchingId = null;
        if (current != null) {
            current.recycle();
            current = null;
        }
        b = null;
        super.onDestroyView();
    }
}