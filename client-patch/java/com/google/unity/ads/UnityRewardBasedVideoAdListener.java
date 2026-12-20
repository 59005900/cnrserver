package com.google.unity.ads;

public interface UnityRewardBasedVideoAdListener {
    void onAdLoaded();
    void onAdFailedToLoad(String errorReason);
    void onAdOpened();
    void onAdStarted();
    void onAdClosed();
    void onAdRewarded(String type, float amount);
    void onAdLeftApplication();
    void onAdCompleted();
}
