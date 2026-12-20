package com.unity.channel.sdk;

public interface LoginCallback {
    void onInitFinished(int result, String message);
    void onLoginFinished(String loginReceipt);
    void onLoginFailed(String message);
}
