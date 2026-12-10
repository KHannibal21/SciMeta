package com.scimeta.app.core.error;

import android.content.Context;

import com.google.gson.Gson;
import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.scimeta.app.R;

import java.io.IOException;
import java.net.ConnectException;
import java.net.SocketTimeoutException;
import java.net.UnknownHostException;

import retrofit2.Response;

/** Backend қатесін адам оқи алатын мәтінге айналдыру. */
public final class ErrorMapper {

    private static final Gson GSON = new Gson();

    private ErrorMapper() { }

    public static ApiException fromHttp(Response<?> response) {
        int code = response.code();
        String body = null;
        try {
            if (response.errorBody() != null) body = response.errorBody().string();
        } catch (IOException ignored) {
            body = null;
        }
        String detail = parseDetail(body);
        if (detail == null || detail.trim().isEmpty()) detail = "HTTP " + code;
        boolean retryable = code == 429 || code >= 500;
        return new ApiException(code, detail, retryable);
    }

    public static ApiException fromThrowable(Context ctx, Throwable t) {
        if (t instanceof ApiException) return (ApiException) t;
        if (t instanceof SocketTimeoutException) {
            return new ApiException(0, ctx.getString(R.string.error_timeout), true);
        }
        if (t instanceof UnknownHostException || t instanceof ConnectException) {
            return new ApiException(0, ctx.getString(R.string.error_network), true);
        }
        if (t instanceof IOException) {
            return new ApiException(0, ctx.getString(R.string.error_network), true);
        }
        String msg = t.getMessage();
        return new ApiException(0,
                msg == null ? ctx.getString(R.string.error_unknown) : msg, false);
    }

    /** FastAPI `detail` — жол немесе Pydantic валидация тізімі болуы мүмкін. */
    private static String parseDetail(String body) {
        if (body == null || body.trim().isEmpty()) return null;
        try {
            JsonElement root = JsonParser.parseString(body);
            if (!root.isJsonObject()) return body;
            JsonObject obj = root.getAsJsonObject();
            JsonElement detail = obj.has("detail") ? obj.get("detail") : obj.get("error");
            if (detail == null || detail.isJsonNull()) return body;
            if (detail.isJsonPrimitive()) return detail.getAsString();
            if (detail.isJsonArray()) {
                JsonArray arr = detail.getAsJsonArray();
                StringBuilder sb = new StringBuilder();
                for (int i = 0; i < arr.size(); i++) {
                    JsonElement el = arr.get(i);
                    if (!el.isJsonObject()) continue;
                    JsonObject e = el.getAsJsonObject();
                    String loc = "";
                    if (e.has("loc") && e.get("loc").isJsonArray()) {
                        JsonArray la = e.getAsJsonArray("loc");
                        StringBuilder ls = new StringBuilder();
                        for (int j = 0; j < la.size(); j++) {
                            if (ls.length() > 0) ls.append(" → ");
                            ls.append(la.get(j).getAsString());
                        }
                        loc = ls.toString();
                    }
                    String msg = e.has("msg") ? e.get("msg").getAsString() : "";
                    if (sb.length() > 0) sb.append('\n');
                    sb.append(loc).append(": ").append(msg);
                }
                return sb.length() > 0 ? sb.toString() : body;
            }
            return GSON.toJson(detail);
        } catch (Exception ignored) {
            return body;
        }
    }
}