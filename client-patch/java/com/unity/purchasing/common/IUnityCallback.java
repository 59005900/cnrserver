package com.unity.purchasing.common;

public interface IUnityCallback {
    void OnSetupFailed(String json);
    void OnProductsRetrieved(String json);
    void OnPurchaseSucceeded(String id, String receipt, String transactionId);
    void OnPurchaseFailed(String json);
}
