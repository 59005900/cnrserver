package com.unity.purchasing.googleplay;

import android.os.Handler;
import android.os.Looper;
import com.unity.purchasing.common.IUnityCallback;
import org.cnrreforged.StubLog;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

// Keep Unity IAP offline and never issue receipts.
public final class GooglePlayPurchasing {
    private final IUnityCallback callback;
    private final Handler main = new Handler(Looper.getMainLooper());

    private GooglePlayPurchasing(IUnityCallback callback) {
        this.callback = callback;
    }

    public static GooglePlayPurchasing instance(IUnityCallback callback) {
        StubLog.call("GooglePlayPurchasing.instance");
        return new GooglePlayPurchasing(callback);
    }

    public void SetFeatures(String features) {}
    public void SetUnityVrEnabled(boolean enabled) {}
    public void FinishTransaction(String product, String transactionId) {}

    public void RetrieveProducts(String json) {
        try {
            JSONArray defs = new JSONArray(json);
            JSONArray products = new JSONArray();
            for (int i = 0; i < defs.length(); i++) {
                String id = defs.getJSONObject(i).getString("storeSpecificId");
                JSONObject metadata = new JSONObject().put("localizedPriceString", "Offline")
                    .put("localizedTitle", id).put("localizedDescription", "Purchases unavailable")
                    .put("isoCurrencyCode", "USD").put("localizedPrice", 0);
                products.put(new JSONObject().put("storeSpecificId", id).put("metadata", metadata));
            }
            StubLog.call("Offline catalogue", products.length());
            main.post(() -> callback.OnProductsRetrieved(products.toString()));
        } catch (JSONException failure) {
            main.post(() -> callback.OnSetupFailed("PurchasingUnavailable"));
        }
    }

    public void Purchase(String product, String payload) {
        String id;
        try {
            id = new JSONObject(product).getString("storeSpecificId");
        } catch (JSONException failure) {
            id = product;
        }
        final String result = "{\"productId\":" + JSONObject.quote(id)
            + ",\"reason\":\"PurchasingUnavailable\",\"message\":\"Offline store\"}";
        StubLog.call("Offline purchase declined", id);
        main.post(() -> callback.OnPurchaseFailed(result));
    }
}
