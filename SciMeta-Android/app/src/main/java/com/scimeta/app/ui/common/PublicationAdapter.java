package com.scimeta.app.ui.common;

import android.content.res.ColorStateList;
import android.view.LayoutInflater;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.annotation.NonNull;
import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.DiffUtil;
import androidx.recyclerview.widget.ListAdapter;
import androidx.recyclerview.widget.RecyclerView;

import com.google.android.material.button.MaterialButton;
import com.google.android.material.card.MaterialCardView;
import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.domain.model.Publication;
import com.scimeta.app.ui.widget.ConfidenceBar;

import androidx.annotation.NonNull;
import androidx.recyclerview.widget.DiffUtil;
import java.util.Objects;

import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/** Тізім және тор режимдері (ViewHolder екі түрі). */
public class PublicationAdapter extends ListAdapter<Publication, RecyclerView.ViewHolder> {

    public interface Listener {
        void onOpen(Publication p);
        void onFavorite(Publication p);
        void onLongPress(Publication p);
        void onStartDrag(RecyclerView.ViewHolder vh);
    }

    private static final int TYPE_LIST = 0;
    private static final int TYPE_GRID = 1;

    private final Listener listener;
    private Set<String> selected = new HashSet<>();
    private String activeId;
    private boolean manualOrder;
    private boolean grid;

    public PublicationAdapter(Listener listener) {
        super(DIFF);
        this.listener = listener;
    }

    public void setSelected(Set<String> ids) {
        selected = ids == null ? Collections.emptySet() : new HashSet<>(ids);
        notifyDataSetChanged();
    }

    public void setActiveId(String id) {
        if (id == null ? activeId == null : id.equals(activeId)) return;
        activeId = id;
        notifyDataSetChanged();
    }

    public void setManualOrder(boolean manual) {
        manualOrder = manual;
        notifyDataSetChanged();
    }

    public void setGrid(boolean value) {
        if (grid == value) return;
        grid = value;
        notifyDataSetChanged();
    }

    public boolean isGrid() {
        return grid;
    }

    private static final DiffUtil.ItemCallback<Publication> DIFF =
            new DiffUtil.ItemCallback<Publication>() {

                @Override
                public boolean areItemsTheSame(@NonNull Publication a, @NonNull Publication b) {
                    return a.id != null && a.id.equals(b.id);
                }

                @Override
                public boolean areContentsTheSame(@NonNull Publication a, @NonNull Publication b) {
                    if (a.updatedAt != b.updatedAt) return false;
                    if (a.favorite != b.favorite) return false;
                    if (a.order != b.order) return false;
                    if (a.viewCount != b.viewCount) return false;
                    if (a.userCorrected != b.userCorrected) return false;
                    if (!Objects.equals(a.serverId, b.serverId)) return false;
                    if (!Objects.equals(a.title, b.title)) return false;
                    if (!Objects.equals(a.category, b.category)) return false;
                    if (!Objects.equals(a.year, b.year)) return false;
                    if (Double.compare(a.confidence, b.confidence) != 0) return false;
                    // ЖАҢА: авторлар мен тегтер де салыстырылады
                    if (!Objects.equals(a.authors, b.authors)) return false;
                    if (!Objects.equals(a.tags, b.tags)) return false;
                    return true;
                }

                @Override
                public Object getChangePayload(@NonNull Publication a, @NonNull Publication b) {
                    // Толық rebind — жартылай payload авторларды өткізіп жіберуі мүмкін
                    return null;
                }
            };

    @Override
    public int getItemViewType(int position) {
        return grid ? TYPE_GRID : TYPE_LIST;
    }

    @NonNull
    @Override
    public RecyclerView.ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
        LayoutInflater inf = LayoutInflater.from(parent.getContext());
        if (viewType == TYPE_GRID) {
            return new GridVH(inf.inflate(R.layout.item_publication_compact, parent, false));
        }
        return new ListVH(inf.inflate(R.layout.item_publication, parent, false));
    }

    @Override
    public void onBindViewHolder(@NonNull RecyclerView.ViewHolder holder, int position) {
        Publication p = getItem(position);
        if (holder instanceof ListVH) ((ListVH) holder).bind(p);
        else ((GridVH) holder).bind(p);
    }

    // ------------------------------------------------------------------

    private void applyCardState(MaterialCardView card, Publication p, int color) {
        boolean isSel = selected.contains(p.id);
        boolean isActive = p.id.equals(activeId);
        int strokeColor;
        int strokeRes;
        if (isSel) {
            strokeColor = ContextCompat.getColor(card.getContext(), R.color.sm_lime_500);
            strokeRes = R.dimen.sp_2;
        } else if (isActive) {
            strokeColor = color;
            strokeRes = R.dimen.sp_2;
        } else {
            strokeColor = ContextCompat.getColor(card.getContext(), R.color.sm_transparent);
            strokeRes = R.dimen.stroke_hair;
        }
        card.setStrokeColor(strokeColor);
        card.setStrokeWidth(card.getResources().getDimensionPixelSize(strokeRes));
        card.setCardBackgroundColor(isActive
                ? Util.withAlpha(color, 18)
                : ContextCompat.getColor(card.getContext(), R.color.sm_transparent));
    }

    private void applyFav(MaterialButton btn, Publication p) {
        btn.setIconResource(p.favorite ? R.drawable.ic_star_filled : R.drawable.ic_star);
        btn.setIconTint(ColorStateList.valueOf(ContextCompat.getColor(
                btn.getContext(), p.favorite ? R.color.sm_amber_500 : R.color.sm_slate_400)));
        btn.setOnClickListener(v -> listener.onFavorite(p));
    }

    class ListVH extends RecyclerView.ViewHolder {
        final MaterialCardView card;
        final View monogram, catDot, dragHandle;
        final TextView monogramText, title, authors, category, year;
        final ConfidenceBar confidence;
        final MaterialButton btnFav;

        ListVH(View v) {
            super(v);
            card = v.findViewById(R.id.card);
            monogram = v.findViewById(R.id.monogram);
            monogramText = v.findViewById(R.id.monogram_text);
            title = v.findViewById(R.id.title);
            authors = v.findViewById(R.id.authors);
            catDot = v.findViewById(R.id.cat_dot);
            category = v.findViewById(R.id.category);
            year = v.findViewById(R.id.year);
            confidence = v.findViewById(R.id.confidence);
            btnFav = v.findViewById(R.id.btn_fav);
            dragHandle = v.findViewById(R.id.drag_handle);
        }

        void bind(Publication p) {
            int color = ContextCompat.getColor(itemView.getContext(),
                    AppConfig.colorRes(p.category));

            title.setText(p.title);
            authors.setText(p.authors.isEmpty() ? "—" : Util.join(p.authors, " · "));
            category.setText(AppConfig.labelRes(p.category));
            category.setTextColor(color);
            year.setText(p.year == null ? "—" : String.valueOf(p.year));
            monogramText.setText(AppConfig.monogram(p.category));
            monogram.setBackgroundTintList(ColorStateList.valueOf(Util.withAlpha(color, 210)));
            catDot.setBackgroundTintList(ColorStateList.valueOf(color));

            confidence.setColors(color, ContextCompat.getColor(
                    itemView.getContext(), R.color.sm_violet_300));
            confidence.setValue((float) p.confidence, false);

            applyFav(btnFav, p);
            applyCardState(card, p, color);

            card.setOnClickListener(v -> {
                if (!selected.isEmpty()) listener.onLongPress(p);
                else listener.onOpen(p);
            });
            card.setOnLongClickListener(v -> {
                listener.onLongPress(p);
                return true;
            });

            boolean showDrag = manualOrder && !grid;
            dragHandle.setVisibility(showDrag ? View.VISIBLE : View.GONE);
            dragHandle.setOnTouchListener((v, e) -> {
                if (e.getActionMasked() == MotionEvent.ACTION_DOWN) listener.onStartDrag(this);
                return false;
            });
        }
    }

    class GridVH extends RecyclerView.ViewHolder {
        final MaterialCardView card;
        final View monogram, catDot;
        final TextView monogramText, title, category;
        final ConfidenceBar confidence;
        final MaterialButton btnFav;

        GridVH(View v) {
            super(v);
            card = v.findViewById(R.id.card);
            monogram = v.findViewById(R.id.monogram);
            monogramText = v.findViewById(R.id.monogram_text);
            title = v.findViewById(R.id.title);
            catDot = v.findViewById(R.id.cat_dot);
            category = v.findViewById(R.id.category);
            confidence = v.findViewById(R.id.confidence);
            btnFav = v.findViewById(R.id.btn_fav);
        }

        void bind(Publication p) {
            int color = ContextCompat.getColor(itemView.getContext(),
                    AppConfig.colorRes(p.category));

            title.setText(p.title);
            category.setText(AppConfig.labelRes(p.category));
            category.setTextColor(color);
            monogramText.setText(AppConfig.monogram(p.category));
            monogram.setBackgroundTintList(ColorStateList.valueOf(Util.withAlpha(color, 210)));
            catDot.setBackgroundTintList(ColorStateList.valueOf(color));
            confidence.setColors(color, ContextCompat.getColor(
                    itemView.getContext(), R.color.sm_violet_300));
            confidence.setValue((float) p.confidence, false);

            applyFav(btnFav, p);
            applyCardState(card, p, color);

            card.setOnClickListener(v -> {
                if (!selected.isEmpty()) listener.onLongPress(p);
                else listener.onOpen(p);
            });
            card.setOnLongClickListener(v -> {
                listener.onLongPress(p);
                return true;
            });
        }
    }
}