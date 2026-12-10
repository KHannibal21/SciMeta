package com.scimeta.app.ui.category;

import android.content.Context;
import android.content.res.ColorStateList;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.core.content.ContextCompat;

import com.scimeta.app.R;
import com.scimeta.app.core.config.AppConfig;
import com.scimeta.app.core.util.Util;
import com.scimeta.app.domain.model.CategoryStat;

import java.util.ArrayList;
import java.util.List;

/**
 * ListView адаптері (талап 9).
 * ТҮЗЕТУ: category_icon — FrameLayout, ImageView ЕМЕС → View типі.
 */
public class CategoryListAdapter extends BaseAdapter {

    private static class ViewHolder {
        final View icon;
        final TextView monogram;
        final TextView title;
        final TextView subtitle;
        final TextView count;
        final ProgressBar bar;

        ViewHolder(View row) {
            icon = row.findViewById(R.id.category_icon);
            monogram = row.findViewById(R.id.category_monogram);
            title = row.findViewById(R.id.category_title);
            subtitle = row.findViewById(R.id.category_subtitle);
            count = row.findViewById(R.id.category_count);
            bar = row.findViewById(R.id.category_bar);
        }
    }

    private final Context context;
    private final LayoutInflater inflater;
    private final List<CategoryStat> items = new ArrayList<>();
    private int maxTotal = 1;

    public CategoryListAdapter(Context context) {
        this.context = context;
        this.inflater = LayoutInflater.from(context);
    }

    public void submit(List<CategoryStat> stats) {
        items.clear();
        if (stats != null) items.addAll(stats);
        maxTotal = 1;
        for (CategoryStat s : items) maxTotal = Math.max(maxTotal, s.total);
        notifyDataSetChanged();
    }

    @Override
    public int getCount() {
        return items.size();
    }

    @Override
    public CategoryStat getItem(int position) {
        return items.get(position);
    }

    @Override
    public long getItemId(int position) {
        return items.get(position).category.hashCode();
    }

    @Override
    public View getView(int position, View convertView, ViewGroup parent) {
        ViewHolder holder;
        View row = convertView;
        if (row == null) {
            row = inflater.inflate(R.layout.item_category, parent, false);
            holder = new ViewHolder(row);
            row.setTag(holder);
        } else {
            holder = (ViewHolder) row.getTag();
        }

        CategoryStat stat = getItem(position);
        int color = ContextCompat.getColor(context, AppConfig.colorRes(stat.category));

        holder.monogram.setText(AppConfig.monogram(stat.category));
        holder.monogram.setTextColor(color);
        holder.icon.setBackgroundTintList(ColorStateList.valueOf(Util.withAlpha(color, 46)));
        holder.title.setText(AppConfig.labelRes(stat.category));
        holder.subtitle.setText(context.getString(
                R.string.category_subtitle_fmt, stat.favorites,
                Util.percent(stat.averageConfidence)));
        holder.count.setText(String.valueOf(stat.total));
        holder.count.setTextColor(color);
        holder.bar.setMax(maxTotal);
        holder.bar.setProgress(stat.total);
        holder.bar.setProgressTintList(ColorStateList.valueOf(color));

        return row;
    }
}