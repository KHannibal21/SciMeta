package com.scimeta.app.ui.detail;

import androidx.annotation.NonNull;
import androidx.fragment.app.Fragment;
import androidx.viewpager2.adapter.FragmentStateAdapter;

/**
 * Үш қойынды. Фрагменттер DetailFragment-тің childFragmentManager-інде тұрады,
 * сондықтан олар ViewModel-ді requireParentFragment() арқылы алады.
 */
public class DetailPagerAdapter extends FragmentStateAdapter {

    private final String publicationId;

    public DetailPagerAdapter(@NonNull Fragment host, String publicationId) {
        super(host);
        this.publicationId = publicationId;
    }

    @NonNull
    @Override
    public Fragment createFragment(int position) {
        switch (position) {
            case 0: return OverviewTabFragment.create(publicationId);
            case 1: return StructureTabFragment.create(publicationId);
            default: return DocumentTabFragment.create(publicationId);
        }
    }

    @Override
    public int getItemCount() {
        return 3;
    }
}