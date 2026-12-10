package com.scimeta.app.ui.detail;

import android.view.LayoutInflater;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.DiffUtil;
import androidx.recyclerview.widget.ListAdapter;
import androidx.recyclerview.widget.RecyclerView;

import com.scimeta.app.databinding.ItemReferenceBinding;

/** Әдебиеттер тізімінің адаптері. */
public class ReferenceAdapter extends ListAdapter<ReferenceAdapter.Row, ReferenceAdapter.VH> {

    public interface Listener {
        void onCopy(int number, String text);
    }

    public static final class Row {
        public final int number;
        public final String text;

        public Row(int number, String text) {
            this.number = number;
            this.text = text;
        }
    }

    private final Listener listener;

    public ReferenceAdapter(Listener listener) {
        super(DIFF);
        this.listener = listener;
    }

    private static final DiffUtil.ItemCallback<Row> DIFF =
            new DiffUtil.ItemCallback<Row>() {
                @Override
                public boolean areItemsTheSame(@NonNull Row a, @NonNull Row b) {
                    return a.number == b.number;
                }

                @Override
                public boolean areContentsTheSame(@NonNull Row a, @NonNull Row b) {
                    return a.number == b.number && a.text.equals(b.text);
                }
            };

    @NonNull
    @Override
    public VH onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        return new VH(ItemReferenceBinding.inflate(
                LayoutInflater.from(parent.getContext()), parent, false));
    }

    @Override
    public void onBindViewHolder(@NonNull VH holder, int position) {
        holder.bind(getItem(position), listener);
    }

    static class VH extends RecyclerView.ViewHolder {

        private final ItemReferenceBinding b;

        VH(ItemReferenceBinding binding) {
            super(binding.getRoot());
            b = binding;
        }

        void bind(Row row, Listener listener) {
            b.refIndex.setText(String.valueOf(row.number));
            b.refText.setText(row.text);
            b.getRoot().setOnClickListener(v -> listener.onCopy(row.number, row.text));
            b.refCopy.setOnClickListener(v -> listener.onCopy(row.number, row.text));
        }
    }
}