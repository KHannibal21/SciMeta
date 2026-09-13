import { IconSymbol } from "@/components/ui/icon-symbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/use-color-scheme";
import {
  getMLStatus,
  isServerAvailable,
  uploadFileAsync,
  type MLStatus,
} from "@/services/backend-api";
import {
  getStoredPublications,
  initializeStorage,
  savePublication,
} from "@/services/publication-storage";
import {
  createFromServerResponse,
  formatConfidence,
  getCategoryColor,
  getFileIcon,
  type Publication,
} from "@/types/publication";
import Constants from "expo-constants";
import * as DocumentPicker from "expo-document-picker";
import { router, useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  Easing,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

// ============================================================================
// КОНСТАНТАЛАР
// ============================================================================
const ALLOWED_FILE_EXTENSIONS = ["pdf", "docx", "doc", "txt"] as const;
type AllowedFileExtension = (typeof ALLOWED_FILE_EXTENSIONS)[number];

const SERVER_CHECK_INTERVAL = 30000; // 30 секунд
const MAX_FILE_SIZE_MB = (Constants.expoConfig?.extra as Record<string, unknown>)?.maxFileSizeMB as number ?? 50;

// ============================================================================
// КӨМЕКШІ ФУНКЦИЯЛАР
// ============================================================================
function getFileExtension(fileName: string): string | null {
  const parts = fileName.split(".");
  return parts.length > 1 ? (parts.pop()?.toLowerCase() ?? null) : null;
}

// ============================================================================
// КОМПОНЕНТТЕР
// ============================================================================
function ModelStatusBadge({
  name,
  loaded,
  colors,
}: {
  name: string;
  loaded: boolean;
  colors: any;
}) {
  return (
    <View
      style={[
        styles.modelBadge,
        {
          backgroundColor: loaded ? colors.tint + "20" : colors.icon + "10",
          borderColor: loaded ? colors.tint + "40" : colors.border,
        },
      ]}
    >
      <IconSymbol
        name={loaded ? "checkmark.circle.fill" : "xmark.circle.fill"}
        size={14}
        color={loaded ? colors.tint : colors.icon}
      />
      <Text
        style={[styles.modelBadgeText, { color: loaded ? colors.tint : colors.icon }]}
        numberOfLines={1}
      >
        {name}
      </Text>
    </View>
  );
}

// ============================================================================
// HOMESCREEN
// ============================================================================
export default function HomeScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? "light"];

  // State
  const [file, setFile] = useState<DocumentPicker.DocumentPickerResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [isPickingDocument, setIsPickingDocument] = useState(false);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [recentPublications, setRecentPublications] = useState<Publication[]>([]);
  const [totalCount, setTotalCount] = useState(0);

  const [serverAvailable, setServerAvailable] = useState<boolean | null>(null);
  const [mlStatus, setMlStatus] = useState<MLStatus | null>(null);

  // Анимациялар
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const scaleAnim = useRef(new Animated.Value(0.9)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // ==========================================================================
  // СЕРВЕР ЖӘНЕ ПУБЛИКАЦИЯЛАРДЫ ЖҮКТЕУ
  // ==========================================================================
  const checkServerStatus = useCallback(async () => {
    try {
      const available = await isServerAvailable();
      setServerAvailable(available);
      if (available) {
        try {
          const status = await getMLStatus();
          setMlStatus(status);
        } catch (e) {
          console.warn("⚠️ ML мәртебесін алу сәтсіз:", e);
          setMlStatus(null); // <-- Сброс, если ошибка
        }
      } else {
        setMlStatus(null);
      }
    } catch (error) {
      console.error("❌ Серверді тексеру сәтсіз:", error);
      setServerAvailable(false);
      setMlStatus(null);
    }
  }, []);

  const loadRecentPublications = useCallback(async () => {
    try {
      const publications = await getStoredPublications();
      setRecentPublications(publications.slice(0, 5));
      setTotalCount(publications.length);
    } catch (error) {
      console.error("❌ Публикацияларды жүктеу сәтсіз:", error);
      setRecentPublications([]);
      setTotalCount(0);
    }
  }, []);

  // ==========================================================================
  // EFFECTS
  // ==========================================================================
  useEffect(() => {
    initializeStorage().catch((error) =>
      console.error("❌ Сақтау орнын инициализациялау сәтсіз:", error)
    );
    loadRecentPublications();
    checkServerStatus();

    // Анимация
    Animated.parallel([
      Animated.timing(fadeAnim, {
        toValue: 1,
        duration: 600,
        useNativeDriver: true,
        easing: Easing.out(Easing.cubic),
      }),
      Animated.spring(scaleAnim, {
        toValue: 1,
        friction: 8,
        tension: 40,
        useNativeDriver: true,
      }),
      Animated.timing(slideAnim, {
        toValue: 0,
        duration: 600,
        useNativeDriver: true,
        easing: Easing.out(Easing.cubic),
      }),
    ]).start();

    const interval = setInterval(checkServerStatus, SERVER_CHECK_INTERVAL);
    return () => clearInterval(interval);
  }, []); // Зависимости оставлены пустыми, т.к. refs не меняются

  useFocusEffect(
    useCallback(() => {
      loadRecentPublications();
      checkServerStatus();
    }, [loadRecentPublications, checkServerStatus])
  );

  // ==========================================================================
  // ҚҰЖАТТЫ ТАҢДАУ ЖӘНЕ ЖІБЕРУ
  // ==========================================================================
  const pickDocument = async () => {
    if (isPickingDocument || isAnalyzing || loading) return;
    if (!serverAvailable) {
      Alert.alert(
        "Сервер қолжетімсіз",
        "Талдау серверіне қосылу мүмкін емес.\n\nТексеріңіз:\n• Backend іске қосылған ба\n• Телефон мен ПК бір Wi-Fi желісінде ме\n• .env файлында IP дұрыс па",
        [
          { text: "Болдырмау", style: "cancel" },
          { text: "Қайта тексеру", onPress: checkServerStatus },
        ]
      );
      return;
    }

    setIsPickingDocument(true);
    try {
      const result = await DocumentPicker.getDocumentAsync({
        type: [
          "application/pdf",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "application/msword",
          "text/plain",
        ],
        copyToCacheDirectory: true,
      });

      if (result.canceled) return;
      const selectedFile = result.assets?.[0];
      if (!selectedFile?.uri || !selectedFile.name) {
        Alert.alert("Қате", "Құжат дұрыс таңдалмады.");
        return;
      }

      const extension = getFileExtension(selectedFile.name);
      if (!extension || !ALLOWED_FILE_EXTENSIONS.includes(extension as AllowedFileExtension)) {
        Alert.alert("Қате", "Қолдау көрсетілмейтін файл түрі. PDF, DOCX немесе TXT таңдаңыз.");
        return;
      }

      const fileSizeMB = (selectedFile.size || 0) / (1024 * 1024);
      if (fileSizeMB > MAX_FILE_SIZE_MB) {
        Alert.alert(
          "Файл тым үлкен",
          `Файл өлшемі: ${fileSizeMB.toFixed(1)} МБ\nМаксималды рұқсат: ${MAX_FILE_SIZE_MB} МБ`
        );
        return;
      }

      setFile(result);
    } catch (error) {
      console.error("❌ Құжатты таңдау қатесі:", error);
      Alert.alert("Қате", "Құжатты таңдау кезінде қате пайда болды");
    } finally {
      setIsPickingDocument(false);
    }
  };

  const handleAnalyze = async () => {
    if (isAnalyzing || loading) return;
    if (!file || file.canceled) return;
    const selectedFile = file.assets?.[0];
    if (!selectedFile?.uri || !selectedFile.name) {
      Alert.alert("Қате", "Таңдалған файл дұрыс емес.");
      return;
    }
    if (!serverAvailable) {
      Alert.alert("Сервер қолжетімсіз", "Талдау серверіне қосылу мүмкін емес.");
      return;
    }

    setIsAnalyzing(true);
    setLoading(true);
    try {
      console.log("🌐 Серверге талдау үшін жүктелуде...");
      const resp = await uploadFileAsync(selectedFile.uri, selectedFile.name);
      console.log("✅ Талдау аяқталды:", {
        id: resp.id,
        title: resp.metadata.title?.slice(0, 50),
        authors: resp.metadata.authors?.length,
        category: resp.metadata.classification?.label,
      });

      const fileType = (() => {
        const ext = getFileExtension(selectedFile.name);
        if (ext === "pdf") return "pdf" as const;
        if (ext === "docx" || ext === "doc") return "docx" as const;
        return "txt" as const;
      })();

      const newPublication = createFromServerResponse(
        resp.id,
        resp.filename,
        resp.metadata,
        fileType
      );
      await savePublication(newPublication);
      await loadRecentPublications();
      router.push(`/details/${newPublication.id}`);
    } catch (error: any) {
      console.error("❌ Талдау қатесі:", error);
      Alert.alert(
        "Талдау қатесі",
        `Құжатты талдау кезінде қате пайда болды:\n${error?.message ?? "Белгісіз қате"}\n\nСервер қосулы екенін және Wi-Fi желісін тексеріңіз.`
      );
    } finally {
      setLoading(false);
      setIsAnalyzing(false);
      setFile(null);
    }
  };

  const onRefresh = async () => {
    setRefreshing(true);
    try {
      await Promise.all([loadRecentPublications(), checkServerStatus()]);
    } catch (error) {
      console.error("❌ Жаңарту сәтсіз:", error);
    } finally {
      setRefreshing(false);
    }
  };

  const countLoadedModels = useMemo(() => {
    if (!mlStatus) return 0;
    let count = 0;
    if (mlStatus.bert_classifier?.loaded) count++;
    if (mlStatus.keybert?.loaded) count++;
    if (mlStatus.spacy?.loaded) count++;
    if (mlStatus.embedder?.loaded) count++;
    if (mlStatus.fallback_tfidf?.loaded) count++;
    return count;
  }, [mlStatus]);

  // ==========================================================================
  // RENDER
  // ==========================================================================
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "left", "right"]}>
      <ScrollView
        contentContainerStyle={styles.scrollContainer}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={onRefresh}
            tintColor={colors.tint}
            colors={[colors.tint]} // Android
          />
        }
      >
        <Animated.View
          style={[
            styles.content,
            {
              opacity: fadeAnim,
              transform: [{ scale: scaleAnim }, { translateY: slideAnim }],
            },
          ]}
        >
          {/* Hero Card */}
          <View style={[styles.heroCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
            <View style={styles.logoContainer}>
              <IconSymbol name="doc.text.fill" size={60} color={colors.tint} />
              <View style={styles.logoTextGroup}>
                <Text style={[styles.logo, { color: colors.text }]}>SciMeta</Text>
                <Text style={[styles.tagline, { color: colors.icon }]}>
                  Ғылыми жарияланымдардың метамәліметін AI арқылы автоматты түрде талдау
                </Text>
              </View>
            </View>
            <View style={styles.featuresContainer}>
              <View style={styles.featureItem}>
                <IconSymbol name="doc.fill" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  Метадеректерді автоматты шығару (тақырып, авторлар, аннотация, кілт сөздер, әдебиеттер)
                </Text>
              </View>
              <View style={styles.featureItem}>
                <IconSymbol name="server.rack" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  Серверде NLP + ML: SciBERT, KeyBERT, spaCy NER
                </Text>
              </View>
              <View style={styles.featureItem}>
                <IconSymbol name="square.and.arrow.up" size={24} color={colors.tint} />
                <Text style={[styles.featureText, { color: colors.text }]}>
                  JSON/BibTeX/XML/Dublin Core экспорт
                </Text>
              </View>
            </View>
          </View>

          {/* Сервер мәртебесі */}
          <Animated.View
            style={[
              styles.serverBadge,
              {
                backgroundColor: serverAvailable === null ? colors.icon + "15" : serverAvailable ? colors.tint + "15" : "#EF444415",
                borderColor: serverAvailable === null ? colors.icon + "30" : serverAvailable ? colors.tint + "30" : "#EF444430",
              },
            ]}
          >
            {serverAvailable === null ? (
              <>
                <ActivityIndicator size="small" color={colors.icon} />
                <Text style={[styles.serverReadyText, { color: colors.icon }]}>Сервер тексерілуде...</Text>
              </>
            ) : serverAvailable ? (
              <>
                <IconSymbol name="checkmark.circle.fill" size={18} color={colors.tint} />
                <Text style={[styles.serverReadyText, { color: colors.tint }]}>Сервер дайын</Text>
                {mlStatus && (
                  <Text style={[styles.serverVersionText, { color: colors.icon }]}>
                    • {countLoadedModels}/5 модель
                  </Text>
                )}
              </>
            ) : (
              <>
                <IconSymbol name="exclamationmark.triangle.fill" size={18} color="#EF4444" />
                <Text style={[styles.serverReadyText, { color: "#EF4444" }]}>Сервер қолжетімсіз</Text>
                <TouchableOpacity onPress={checkServerStatus} style={styles.retryButton}>
                  <Text style={[styles.retryButtonText, { color: "#EF4444" }]}>Қайта тексеру</Text>
                </TouchableOpacity>
              </>
            )}
          </Animated.View>

          {/* ML статусы */}
          {serverAvailable && mlStatus && (
            <Animated.View style={[styles.mlStatusCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
              <Text style={[styles.mlStatusTitle, { color: colors.text }]}>ML Модельдері:</Text>
              <View style={styles.mlStatusGrid}>
                <ModelStatusBadge name="SciBERT" loaded={mlStatus.bert_classifier?.loaded ?? false} colors={colors} />
                <ModelStatusBadge name="KeyBERT" loaded={mlStatus.keybert?.loaded ?? false} colors={colors} />
                <ModelStatusBadge name="spaCy" loaded={mlStatus.spacy?.loaded ?? false} colors={colors} />
                <ModelStatusBadge name="Embedder" loaded={mlStatus.embedder?.loaded ?? false} colors={colors} />
                <ModelStatusBadge name="TF-IDF" loaded={mlStatus.fallback_tfidf?.loaded ?? false} colors={colors} />
              </View>
            </Animated.View>
          )}

          {/* Статистика */}
          <View style={[styles.statsContainer, { borderColor: colors.border, backgroundColor: colors.cardBackground }]}>
            <Text style={[styles.statsText, { color: colors.text }]}>
              Барлығы өңделген: <Text style={{ fontWeight: "bold", color: colors.tint }}>{totalCount}</Text> жарияланым
            </Text>
          </View>

          {/* Кнопка выбора */}
          <TouchableOpacity
            style={[styles.button, { backgroundColor: colors.tint }, (loading || isAnalyzing) && { opacity: 0.5 }]}
            onPress={pickDocument}
            disabled={loading || isAnalyzing || isPickingDocument}
            activeOpacity={0.8}
          >
            <IconSymbol name="arrow.up.doc.fill" size={24} color="#fff" style={styles.buttonIcon} />
            <Text style={styles.buttonText}>Құжатты таңдау</Text>
          </TouchableOpacity>

          {/* Информация о файле */}
          {file && !file.canceled && (
            <View style={[styles.fileInfo, { borderColor: colors.border, backgroundColor: colors.cardBackground }]}>
              <IconSymbol name="doc.fill" size={24} color={colors.tint} />
              <View style={styles.fileDetails}>
                <Text style={[styles.fileName, { color: colors.text }]} numberOfLines={1}>
                  {file.assets[0].name}
                </Text>
                <Text style={[styles.fileSize, { color: colors.icon }]}>
                  {(file.assets[0].size! / 1024).toFixed(1)} KB
                </Text>
              </View>
              {!loading && !isAnalyzing && (
                <TouchableOpacity onPress={() => setFile(null)}>
                  <IconSymbol name="xmark" size={20} color={colors.icon} />
                </TouchableOpacity>
              )}
            </View>
          )}

          {/* Кнопка анализа */}
          {file && !file.canceled && !loading && !isAnalyzing && (
            <TouchableOpacity
              style={[styles.analyzeButton, { backgroundColor: serverAvailable ? colors.tint : colors.icon }, !serverAvailable && { opacity: 0.6 }]}
              onPress={handleAnalyze}
              disabled={!serverAvailable}
              activeOpacity={0.8}
            >
              <IconSymbol name="wand.and.stars" size={24} color="#fff" style={styles.buttonIcon} />
              <Text style={styles.buttonText}>{serverAvailable ? "Серверде талдау" : "Сервер қолжетімсіз"}</Text>
            </TouchableOpacity>
          )}

          {/* Индикатор загрузки */}
          {(loading || isAnalyzing) && (
            <View style={styles.loading}>
              <ActivityIndicator size="large" color={colors.tint} />
              <Text style={[styles.loadingText, { color: colors.icon }]}>
                {isAnalyzing ? "Серверде талдануда..." : "Өңделуде..."}
              </Text>
              <Text style={[styles.loadingSubtext, { color: colors.icon }]}>
                NER • Классификация • Эмбеддинг • Кілт сөздер
              </Text>
              <Text style={[styles.loadingSubtext, { color: colors.icon, marginTop: 4, fontSize: 11 }]}>
                Бұл 30-60 секунд алуы мүмкін. Күтіңіз...
              </Text>
            </View>
          )}

          {/* Соңғы жарияланымдар */}
          {recentPublications.length > 0 && (
            <View style={styles.recentSection}>
              <View style={styles.recentHeader}>
                <Text style={[styles.recentTitleHeader, { color: colors.text }]}>Соңғы жарияланымдар</Text>
                <TouchableOpacity onPress={() => router.push("/(tabs)/library")}>
                  <Text style={[styles.recentSeeAll, { color: colors.tint }]}>Барлығы</Text>
                </TouchableOpacity>
              </View>
              <View style={styles.recentListVertical}>
                {recentPublications.map((item) => {
                  const categoryColor = getCategoryColor(item.category, colors.tint);
                  return (
                    <TouchableOpacity
                      key={item.id}
                      style={[
                        styles.recentCardVertical,
                        {
                          backgroundColor: colors.cardBackground,
                          borderColor: colors.border,
                          borderLeftColor: categoryColor,
                          borderLeftWidth: 4,
                        },
                      ]}
                      onPress={() => router.push(`/details/${item.id}`)}
                      activeOpacity={0.7}
                    >
                      <IconSymbol name={getFileIcon(item.fileType) as any} size={28} color={colors.tint} style={styles.recentIcon} />
                      <View style={styles.recentCardContent}>
                        <Text style={[styles.recentTitle, { color: colors.text }]} numberOfLines={1}>
                          {item.title}
                        </Text>
                        <Text style={[styles.recentMeta, { color: colors.icon }]} numberOfLines={1}>
                          {item.authors.length > 0
                            ? item.authors.slice(0, 2).join(", ") +
                              (item.authors.length > 2 ? ` +${item.authors.length - 2}` : "")
                            : "Автор не указан"}{" "}
                          {item.year ? `• ${item.year}` : ""}
                        </Text>
                        {item.category && (
                          <View style={[styles.categoryBadge, { backgroundColor: categoryColor + "20" }]}>
                            <Text style={[styles.categoryBadgeText, { color: categoryColor }]} numberOfLines={1}>
                              {item.category}
                              {item.classificationConfidence ? ` • ${formatConfidence(item.classificationConfidence)}` : ""}
                            </Text>
                          </View>
                        )}
                      </View>
                      <IconSymbol name="chevron.right" size={18} color={colors.icon} />
                    </TouchableOpacity>
                  );
                })}
              </View>
            </View>
          )}

          {/* Бос күй */}
          {recentPublications.length === 0 && !loading && !isAnalyzing && (
            <View style={styles.emptyRecent}>
              <IconSymbol name="books.vertical.fill" size={40} color={colors.icon} />
              <Text style={[styles.emptyRecentText, { color: colors.icon }]}>
                Әзірге ешқандай жарияланым жоқ. Бірінші құжатты жүктеңіз!
              </Text>
            </View>
          )}
        </Animated.View>
      </ScrollView>
    </SafeAreaView>
  );
}

// ============================================================================
// СТИЛЬДЕР
// ============================================================================
const styles = StyleSheet.create({
  scrollContainer: { flexGrow: 1 },
  content: { flex: 1, width: "100%", alignItems: "center", padding: 20 },

  heroCard: {
    width: "100%",
    borderWidth: 1,
    borderRadius: 24,
    padding: 22,
    marginBottom: 24,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.06,
    shadowRadius: 16,
    elevation: 4,
  },
  logoContainer: { flexDirection: "row", alignItems: "center" },
  logoTextGroup: { marginLeft: 14, flex: 1 },
  logo: { fontSize: 40, fontWeight: "800", letterSpacing: 1 },
  tagline: { fontSize: 15, lineHeight: 22, marginTop: 8 },
  featuresContainer: { width: "100%", marginTop: 24 },
  featureItem: { flexDirection: "row", alignItems: "flex-start", marginBottom: 14, paddingRight: 8 },
  featureText: { fontSize: 15, lineHeight: 22, marginLeft: 12, flex: 1 },

  serverBadge: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    paddingVertical: 8,
    borderRadius: 20,
    borderWidth: 1,
    alignSelf: "center",
    marginBottom: 16,
    gap: 6,
  },
  serverReadyText: { fontSize: 13, fontWeight: "700" },
  serverVersionText: { fontSize: 11, fontWeight: "600" },
  retryButton: { paddingHorizontal: 8, paddingVertical: 2, marginLeft: 4 },
  retryButtonText: { fontSize: 12, fontWeight: "700" },

  mlStatusCard: { width: "100%", borderWidth: 1, borderRadius: 16, padding: 14, marginBottom: 16 },
  mlStatusTitle: { fontSize: 13, fontWeight: "700", marginBottom: 10 },
  mlStatusGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  modelBadge: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 12,
    borderWidth: 1,
    gap: 4,
  },
  modelBadgeText: { fontSize: 11, fontWeight: "700" },

  statsContainer: { width: "100%", borderWidth: 1, borderRadius: 20, padding: 18, marginBottom: 20, alignItems: "center" },
  statsText: { fontSize: 17, lineHeight: 24, textAlign: "center" },

  button: {
    flexDirection: "row",
    paddingHorizontal: 28,
    paddingVertical: 15,
    borderRadius: 16,
    marginBottom: 16,
    width: "100%",
    alignItems: "center",
    justifyContent: "center",
  },
  buttonIcon: { marginRight: 10 },
  buttonText: { color: "#fff", fontSize: 17, fontWeight: "700" },

  fileInfo: {
    flexDirection: "row",
    alignItems: "center",
    borderWidth: 1,
    borderRadius: 16,
    padding: 16,
    width: "100%",
    marginBottom: 18,
  },
  fileDetails: { flex: 1, marginLeft: 14 },
  fileName: { fontSize: 16, fontWeight: "700", marginBottom: 4 },
  fileSize: { fontSize: 14, color: "#6B7280" },

  analyzeButton: {
    flexDirection: "row",
    paddingHorizontal: 28,
    paddingVertical: 15,
    borderRadius: 16,
    width: "100%",
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 20,
  },

  loading: { marginTop: 10, marginBottom: 20, alignItems: "center" },
  loadingText: { marginTop: 10, fontSize: 16, fontWeight: "600" },
  loadingSubtext: { marginTop: 4, fontSize: 13, fontStyle: "italic" },

  recentSection: { width: "100%", marginTop: 10 },
  recentHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 16 },
  recentTitleHeader: { fontSize: 18, fontWeight: "800" },
  recentSeeAll: { fontSize: 15, fontWeight: "700" },
  recentListVertical: { marginTop: 8 },
  recentCardVertical: {
    flexDirection: "row",
    alignItems: "center",
    borderWidth: 1,
    borderRadius: 18,
    padding: 16,
    marginBottom: 14,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.05,
    shadowRadius: 16,
    elevation: 3,
  },
  recentIcon: { marginRight: 12 },
  recentCardContent: { flex: 1 },
  recentTitle: { fontSize: 16, fontWeight: "600", marginBottom: 2 },
  recentMeta: { fontSize: 14 },
  categoryBadge: {
    alignSelf: "flex-start",
    paddingHorizontal: 8,
    paddingVertical: 3,
    borderRadius: 8,
    marginTop: 6,
    maxWidth: "95%",
  },
  categoryBadgeText: { fontSize: 11, fontWeight: "700", overflow: "hidden" },

  emptyRecent: {
    width: "100%",
    borderWidth: 1,
    borderRadius: 20,
    borderStyle: "dashed",
    padding: 28,
    alignItems: "center",
  },
  emptyRecentText: { marginTop: 16, fontSize: 16, textAlign: "center", lineHeight: 24 },
});