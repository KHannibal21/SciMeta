package com.scimeta.app.ui.onboarding;

import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;

import com.scimeta.app.R;
import com.scimeta.app.databinding.FragmentOnboardingPageBinding;

/** Онбордингтің бір беті. Мазмұны индекс бойынша алынады. */
public class OnboardingPageFragment extends Fragment {

    private static final String ARG_INDEX = "index";

    private static final int[] TITLES = {
            R.string.onb_1_title, R.string.onb_2_title,
            R.string.onb_3_title, R.string.onb_4_title
    };

    private static final int[] BODIES = {
            R.string.onb_1_body, R.string.onb_2_body,
            R.string.onb_3_body, R.string.onb_4_body
    };

    private static final int[] ACCENTS = {
            R.color.sm_violet_600, R.color.sm_lime_600,
            R.color.sm_blue_600, R.color.sm_amber_500
    };

    public static int pageCount() {
        return TITLES.length;
    }

    public static int accentColorRes(int index) {
        return ACCENTS[Math.max(0, Math.min(ACCENTS.length - 1, index))];
    }

    public static OnboardingPageFragment create(int index) {
        OnboardingPageFragment f = new OnboardingPageFragment();
        Bundle args = new Bundle();
        args.putInt(ARG_INDEX, index);
        f.setArguments(args);
        return f;
    }

    private FragmentOnboardingPageBinding b;

    @Nullable
    @Override
    public View onCreateView(@NonNull LayoutInflater i, @Nullable ViewGroup c,
                             @Nullable Bundle s) {
        b = FragmentOnboardingPageBinding.inflate(i, c, false);
        return b.getRoot();
    }

    @Override
    public void onViewCreated(@NonNull View view, @Nullable Bundle s) {
        int index = getArguments() != null ? getArguments().getInt(ARG_INDEX, 0) : 0;
        index = Math.max(0, Math.min(TITLES.length - 1, index));

        b.pageTitle.setText(TITLES[index]);
        b.pageBody.setText(BODIES[index]);
        b.illustration.setScene(index);
        b.illustration.setAccent(ContextCompat.getColor(requireContext(), ACCENTS[index]));
    }

    @Override
    public void onDestroyView() {
        b = null;
        super.onDestroyView();
    }
}