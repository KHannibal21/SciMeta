package com.scimeta.app.data.remote.api;

import com.scimeta.app.core.config.Endpoints;
import com.scimeta.app.data.remote.dto.BackupDto;
import com.scimeta.app.data.remote.dto.DeleteResponseDto;
import com.scimeta.app.data.remote.dto.FeedbackRequestDto;
import com.scimeta.app.data.remote.dto.FeedbackResponseDto;
import com.scimeta.app.data.remote.dto.HealthDto;
import com.scimeta.app.data.remote.dto.MLStatusDto;
import com.scimeta.app.data.remote.dto.MetadataDto;
import com.scimeta.app.data.remote.dto.PatchRequestDto;
import com.scimeta.app.data.remote.dto.PublicationListItemDto;
import com.scimeta.app.data.remote.dto.SearchRequestDto;
import com.scimeta.app.data.remote.dto.SearchResponseDto;
import com.scimeta.app.data.remote.dto.StatisticsDto;
import com.scimeta.app.data.remote.dto.TrainRequestDto;
import com.scimeta.app.data.remote.dto.TrainResponseDto;
import com.scimeta.app.data.remote.dto.UploadResponseDto;

import java.util.List;
import java.util.Map;

import okhttp3.MultipartBody;
import retrofit2.Call;
import retrofit2.http.Body;
import retrofit2.http.DELETE;
import retrofit2.http.GET;
import retrofit2.http.Multipart;
import retrofit2.http.PATCH;
import retrofit2.http.POST;
import retrofit2.http.Part;
import retrofit2.http.Path;
import retrofit2.http.Query;

/** SciMeta FastAPI контрактісі. */
public interface SciMetaApi {

    // ─────────── AUTH ───────────
    @retrofit2.http.POST("auth/register")
    retrofit2.Call<com.scimeta.app.data.remote.dto.AuthResponseDto> register(
            @retrofit2.http.Body com.scimeta.app.data.remote.dto.RegisterRequestDto body);

    @retrofit2.http.POST("auth/login")
    retrofit2.Call<com.scimeta.app.data.remote.dto.AuthResponseDto> login(
            @retrofit2.http.Body com.scimeta.app.data.remote.dto.LoginRequestDto body);

    @retrofit2.http.POST("auth/logout")
    retrofit2.Call<com.scimeta.app.data.remote.dto.LogoutResponseDto> logout();

    @retrofit2.http.GET("auth/me")
    retrofit2.Call<com.scimeta.app.data.remote.dto.UserDto> me();

    @retrofit2.http.POST("auth/password")
    retrofit2.Call<com.scimeta.app.data.remote.dto.LogoutResponseDto> changePassword(
            @retrofit2.http.Body com.scimeta.app.data.remote.dto.ChangePasswordDto body);

    @retrofit2.http.PATCH("auth/profile")
    retrofit2.Call<com.scimeta.app.data.remote.dto.UserDto> updateProfile(
            @retrofit2.http.Body com.scimeta.app.data.remote.dto.ProfilePatchDto body);

    @retrofit2.http.Streaming
    @retrofit2.http.GET("documents/{id}/file")
    retrofit2.Call<okhttp3.ResponseBody> downloadDocument(
            @retrofit2.http.Path("id") int id);

    @GET(Endpoints.HEALTH)
    Call<HealthDto> health();

    @GET(Endpoints.ML_STATUS)
    Call<MLStatusDto> mlStatus();

    @GET(Endpoints.STATISTICS)
    Call<StatisticsDto> statistics();

    @Multipart
    @POST(Endpoints.UPLOAD)
    Call<UploadResponseDto> upload(@Part MultipartBody.Part file);

    @GET(Endpoints.PUBLICATIONS)
    Call<List<PublicationListItemDto>> publications(
            @Query("offset") int offset,
            @Query("limit") int limit,
            @Query("q") String query
    );

    @GET(Endpoints.SEARCH)
    Call<List<PublicationListItemDto>> textSearch(
            @Query("q") String query,
            @Query("limit") int limit
    );

    @POST(Endpoints.SEARCH)
    Call<SearchResponseDto> semanticSearch(@Body SearchRequestDto body);

    @GET("metadata/{id}")
    Call<MetadataDto> metadata(@Path("id") int id);

    @GET("metadata/{id}/raw")
    Call<String> raw(@Path("id") int id);

    @GET("metadata/{id}/export")
    Call<String> export(@Path("id") int id, @Query("format") String format);

    @PATCH("metadata/{id}")
    Call<MetadataDto> patch(@Path("id") int id, @Body PatchRequestDto body);

    @DELETE("metadata/{id}")
    Call<DeleteResponseDto> delete(@Path("id") int id, @Query("hard") boolean hard);

    @POST("reanalyze/{id}")
    Call<MetadataDto> reanalyze(@Path("id") int id);

    @POST(Endpoints.FEEDBACK)
    Call<FeedbackResponseDto> feedback(@Body FeedbackRequestDto body);

    @GET(Endpoints.FEEDBACK)
    Call<Map<String, Object>> feedbackList();

    @POST(Endpoints.TRAIN)
    Call<TrainResponseDto> train(@Body TrainRequestDto body);

    @POST(Endpoints.BACKUP)
    Call<BackupDto> backup();
}