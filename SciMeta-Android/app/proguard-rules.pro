-keepattributes Signature, InnerClasses, EnclosingMethod
-keepattributes RuntimeVisibleAnnotations, RuntimeVisibleParameterAnnotations
-keepattributes AnnotationDefault
-keepattributes *Annotation*

# Domain + DTO + Room entities are reflected over by Gson / Room
-keep class com.scimeta.app.domain.model.** { *; }
-keep class com.scimeta.app.data.remote.dto.** { *; }
-keep class com.scimeta.app.data.local.entity.** { *; }
-keep class com.scimeta.app.data.local.db.Converters { *; }

-keepclassmembers class * extends androidx.lifecycle.ViewModel { <init>(...); }
-keep class * extends androidx.room.RoomDatabase { <init>(); }
-keep @androidx.room.Entity class * { *; }

# Retrofit
-keepclasseswithmembers class com.scimeta.app.data.remote.api.SciMetaApi {
    <methods>;
}
-keep,allowobfuscation,allowshrinking interface retrofit2.Call
-keep,allowobfuscation,allowshrinking class retrofit2.Response
-keep,allowobfuscation,allowshrinking class kotlin.coroutines.Continuation
-dontwarn retrofit2.**
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**

# Gson
-keep class com.google.gson.reflect.TypeToken { *; }
-keep class * extends com.google.gson.reflect.TypeToken