package com.google.unity.ads;

public interface UnityAdLoaderListener {
    void onCustomTemplateAdLoaded(Object ad);
    void onAdFailedToLoad(String errorReason);
}
