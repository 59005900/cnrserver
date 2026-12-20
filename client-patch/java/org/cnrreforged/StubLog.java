package org.cnrreforged;

import android.util.Log;

// Missing SDKs are replaced by stubs that log calls without contacting providers.
public final class StubLog {
    public static final String TAG = "CnrStub";

    private StubLog() {}

    public static void call(String where, Object... args) {
        StringBuilder sb = new StringBuilder(where).append('(');
        for (int i = 0; i < args.length; i++) {
            if (i > 0) sb.append(", ");
            sb.append(args[i]);
        }
        Log.i(TAG, sb.append(')').toString());
    }
}
