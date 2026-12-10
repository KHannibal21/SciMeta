package com.scimeta.app.ui.detail;

import android.content.res.ColorStateList;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.DiffUtil;
import androidx.recyclerview.widget.ListAdapter;
import androidx.recyclerview.widget.RecyclerView;

import com.scimeta.app.R;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.databinding.ItemStructureEntityBinding;
import com.scimeta.app.databinding.ItemStructureHeaderBinding;
import com.scimeta.app.databinding.ItemStructureReferenceBinding;
import com.scimeta.app.databinding.ItemStructureSectionBinding;
import com.scimeta.app.domain.model.Publication;

/** Құрылым тізімі: тақырыпшалар, бөлімдер, сілтемелер, нысандар. */
public class StructureAdapter extends ListAdapter<StructureAdapter.Row, RecyclerView.ViewHolder> {

    public interface Listener {
        void onCopy(String label, String value);
    }

    public static final class Row {
        static final int HEADER = 0;
        static final int SECTION = 1;
        static final int REFERENCE = 2;
        static final int ENTITY = 3;

        final int type;
        final String title;
        final String subtitle;
        final String badge;
        final int index;

        private Row(int type, String title, String subtitle, String badge, int index) {
            this.type = type;
            this.title = title;
            this.subtitle = subtitle;
            this.badge = badge;
            this.index = index;
        }

        public static Row header(String title) {
            return new Row(HEADER, title, null, null, 0);
        }

        public static Row section(Publication.Section s) {
            return new Row(SECTION, s.title,
                    s.number == null ? null : s.number, null, s.level);
        }

        public static Row reference(String text, int number) {
            return new Row(REFERENCE, text, null, String.valueOf(number), 0);
        }

        public static Row entity(Publication.Entity e) {
            return new Row(ENTITY, e.text, null, e.type, 0);
        }

        String key() {
            return type + "|" + title + "|" + subtitle + "|" + badge;
        }
    }

    private final Listener listener;

    public StructureAdapter(Listener listener) {
        super(DIFF);
        this.listener = listener;
    }

    private static final DiffUtil.ItemCallback<Row> DIFF = new DiffUtil.ItemCallback<Row>() {
        @Override
        public boolean areItemsTheSame(@NonNull Row a, @NonNull Row b) {
            return a.key().equals(b.key());
        }

        @Override
        public boolean areContentsTheSame(@NonNull Row a, @NonNull Row b) {
            return a.key().equals(b.key()) && a.index == b.index;
        }
    };

    @Override
    public int getItemViewType(int position) {
        return getItem(position).type;
    }

    @NonNull
    @Override
    public RecyclerView.ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        LayoutInflater inf = LayoutInflater.from(parent.getContext());
        switch (viewType) {
            case Row.HEADER:
                return new HeaderVH(ItemStructureHeaderBinding.inflate(inf, parent, false));
            case Row.SECTION:
                return new SectionVH(ItemStructureSectionBinding.inflate(inf, parent, false));
            case Row.REFERENCE:
                return new ReferenceVH(ItemStructureReferenceBinding.inflate(inf, parent, false));
            default:
                return new EntityVH(ItemStructureEntityBinding.inflate(inf, parent, false));
        }
    }

    @Override
    public void onBindViewHolder(@NonNull RecyclerView.ViewHolder holder, int position) {
        Row row = getItem(position);
        if (holder instanceof HeaderVH) ((HeaderVH) holder).bind(row);
        else if (holder instanceof SectionVH) ((SectionVH) holder).bind(row);
        else if (holder instanceof ReferenceVH) ((ReferenceVH) holder).bind(row, listener);
        else if (holder instanceof EntityVH) ((EntityVH) holder).bind(row, listener);
    }

    static class HeaderVH extends RecyclerView.ViewHolder {
        private final ItemStructureHeaderBinding b;

        HeaderVH(ItemStructureHeaderBinding binding) {
            super(binding.getRoot());
            b = binding;
        }

        void bind(Row row) {
            b.headerTitle.setText(row.title);
        }
    }

    static class SectionVH extends RecyclerView.ViewHolder {
        private final ItemStructureSectionBinding b;

        SectionVH(ItemStructureSectionBinding binding) {
            super(binding.getRoot());
            b = binding;
        }

        void bind(Row row) {
            b.sectionNumber.setText(row.subtitle == null ? "•" : row.subtitle);
            b.sectionTitle.setText(row.title);
            int pad = (row.index > 1 ? (row.index - 1) * 12 : 0);
            int base = b.getRoot().getResources().getDimensionPixelSize(R.dimen.sp_12);
            b.getRoot().setPadding(base + pad, b.getRoot().getPaddingTop(),
                    base, b.getRoot().getPaddingBottom());
        }
    }

    static class ReferenceVH extends RecyclerView.ViewHolder {
        private final ItemStructureReferenceBinding b;

        ReferenceVH(ItemStructureReferenceBinding binding) {
            super(binding.getRoot());
            b = binding;
        }

        void bind(Row row, Listener listener) {
            b.refIndex.setText(row.badge);
            b.refText.setText(row.title);
            b.getRoot().setOnClickListener(v ->
                    listener.onCopy("Reference " + row.badge, row.title));
        }
    }

    static class EntityVH extends RecyclerView.ViewHolder {
        private final ItemStructureEntityBinding b;

        EntityVH(ItemStructureEntityBinding binding) {
            super(binding.getRoot());
            b = binding;
        }

        void bind(Row row, Listener listener) {
            b.entityText.setText(row.title);
            b.entityType.setText(row.badge);
            int color = entityColor(row.badge);
            b.entityType.setBackgroundTintList(ColorStateList.valueOf(Util.withAlpha(color, 46)));
            b.entityType.setTextColor(color);
            b.getRoot().setOnClickListener(v -> listener.onCopy(row.badge, row.title));
        }

        private int entityColor(String type) {
            int res = R.color.sm_slate_400;
            if (type == null) return ContextCompat.getColor(itemView.getContext(), res);
            switch (type.toUpperCase(LocaleHolder.US)) {
                case "PERSON":
                case "PER":
                    res = R.color.sm_blue_600; break;
                case "ORG":
                    res = R.color.sm_violet_500; break;
                case "LOC":
                case "GPE":
                    res = R.color.sm_green_500; break;
                case "DATE":
                    res = R.color.sm_amber_500; break;
                case "CONCEPT":
                    res = R.color.sm_magenta_500; break;
                default:
                    res = R.color.sm_slate_400; break;
            }
            return ContextCompat.getColor(itemView.getContext(), res);
        }
    }

    /** Locale импортсын ViewHolder ішінде ұстау үшін көмекші. */
    private static final class LocaleHolder {
        static final java.util.Locale US = java.util.Locale.US;
    }
}