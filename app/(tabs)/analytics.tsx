import { IconSymbol, type IconSymbolName } from "@/components/ui/icon-symbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/use-color-scheme";
import { getMLStatus, isServerAvailable, type MLStatus } from "@/services/backend-api";
import {
  clearAllData,
  exportData,
  getPublicationStats,
  getStorageSize,
  getStoredPublications,
  importData,
} from "@/services/publication-storage";
import type { Publication, PublicationStats } from "@/types/publication";
import { formatConfidence, getCategoryColor } from "@/types/publication";
import * as DocumentPicker from "expo-document-picker";
import * as FileSystem from "expo-file-system/legacy";
import { useFocusEffect } from "expo-router";
import * as Sharing from "expo-sharing";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  Dimensions,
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

const { width: SCREEN_WIDTH } = Dimensions.get("window");
const CHART_HEIGHT = 140; // Сәл биігірек
const BAR_WIDTH = 32; // Сәл жіңішке (көбірек орын)
const CONTAINER_PADDING = 20;
const STAT_CARD_GAP = 12;

// ============================================================================
// АНИМАЦИЯЛЫ БАР КОМПОНЕНТІ
// ============================================================================

const AnimatedBar = ({
  value,
  maxValue,
  color,
  delay = 0,
}: {
  value: number;
  maxValue: number;
  color: string;
  delay?: number;
}) => {
  const heightAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const timer = setTimeout(() => {
      Animated.spring(heightAnim, {
        toValue: (value / maxValue) * CHART_HEIGHT,
        friction: 6,
        tension: 40,
        useNativeDriver: false, // height анимациясы үшін false керек
      }).start();
    }, delay);

    return () => clearTimeout(timer);
  }, [value, maxValue, heightAnim, delay]);

  return (
    <Animated.View
      style={[
        styles.bar,
        {
          height: heightAnim,
          backgroundColor: color,
        },
      ]}
    />
  );
};

// ============================================================================
// ПРОГРЕСС БАР КОМПОНЕНТІ
// ============================================================================

const ProgressBar = ({
  percentage,
  color,
  delay = 0,
}: {
  percentage: number;
  color: string;
  delay?: number;
}) => {
  const widthAnim = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const timer = setTimeout(() => {
      Animated.spring(widthAnim, {
        toValue: percentage,
        friction: 7,
        tension: 40,
        useNativeDriver: false,
      }).start();
    }, delay);

    return () => clearTimeout(timer);
  }, [percentage, widthAnim, delay]);

  return (
    <View style={styles.progressBarContainer}>
      <Animated.View
        style={[
          styles.progressBar,
          {
            width: widthAnim.interpolate({
              inputRange: [0, 100],
              outputRange: ["0%", "100%"],
            }),
            backgroundColor: color,
          },
        ]}
      />
    </View>
  );
};

// ============================================================================
// КОМПОНЕНТ
// ============================================================================

export default function AnalyticsScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? "light"];

  // ==========================================================================
  // STATE
  // ==========================================================================
  const [stats, setStats] = useState<PublicationStats | null>(null);
  const [publications, setPublications] = useState<Publication[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [serverAvailable, setServerAvailable] = useState<boolean | null>(null);
  const [mlStatus, setMlStatus] = useState<MLStatus | null>(null);
  const [storageSize, setStorageSize] = useState<number>(0);
  const [isExporting, setIsExporting] = useState(false);
  const [isImporting, setIsImporting] = useState(false);

  // ==========================================================================
  // АНИМАЦИЯЛАР
  // ==========================================================================
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // ==========================================================================
  // ДЕРЕКТЕРДІ ЖҮКТЕУ
  // ==========================================================================
  const loadData = useCallback(async () => {
    try {
      const [statsData, pubsData, size] = await Promise.all([
        getPublicationStats(),
        getStoredPublications(),
        getStorageSize(),
      ]);

      setStats(statsData);
      setPublications(pubsData);
      setStorageSize(size);

      // Серверді тексеру
      const available = await isServerAvailable();
      setServerAvailable(available);

      if (available) {
        try {
          const status = await getMLStatus();
          setMlStatus(status);
        } catch (e) {
          console.warn("⚠️  ML мәртебесін алу сәтсіз:", e);
          setMlStatus(null);
        }
      } else {
        setMlStatus(null);
      }
    } catch (error) {
      console.error("❌ Аналитиканы жүктеу сәтсіз:", error);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  // ==========================================================================
  // EFFECTS
  // ==========================================================================
  useEffect(() => {
    loadData();

    Animated.parallel([
      Animated.timing(fadeAnim, {
        toValue: 1,
        duration: 500,
        useNativeDriver: true,
      }),
      Animated.timing(slideAnim, {
        toValue: 0,
        duration: 500,
        useNativeDriver: true,
      }),
    ]).start();
  }, [fadeAnim, slideAnim, loadData]);

  useFocusEffect(
    useCallback(() => {
      loadData();
    }, [loadData])
  );

  // ==========================================================================
  // ӘРЕКЕТТЕР
  // ==========================================================================
  const onRefresh = useCallback(() => {
    setRefreshing(true);
    loadData();
  }, [loadData]);

  const handleExportData = async () => {
    if (isExporting) return;

    if (publications.length === 0) {
      Alert.alert(
        "Экспорттау мүмкін емес",
        "Экспорттау үшін кем дегенде бір публикация болуы керек."
      );
      return;
    }

    setIsExporting(true);
    try {
      const json = await exportData();
      const timestamp = new Date().toISOString().replace(/[:.]/g, "-");
      const path =
        FileSystem.documentDirectory + `scimeta_backup_${timestamp}.json`;
      await FileSystem.writeAsStringAsync(path, json);

      if (await Sharing.isAvailableAsync()) {
        await Sharing.shareAsync(path, {
          mimeType: "application/json",
          dialogTitle: "Деректерді экспорттау",
        });
        console.log("✅ Деректер экспортталды");
      } else {
        Alert.alert("✅ Экспорт аяқталды", `Файл сақталды:\n${path}`);
      }
    } catch (error) {
      console.error("❌ Экспорт сәтсіз:", error);
      Alert.alert("Қате", "Деректерді экспорттау мүмкін болмады");
    } finally {
      setIsExporting(false);
    }
  };

  const handleImportData = async () => {
    if (isImporting) return;

    Alert.alert(
      "Деректерді импорттау",
      "JSON файлынан деректерді импорттау ағымдағы деректермен біріктіріледі. Жалғастырасыз ба?",
      [
        { text: "Болдырмау", style: "cancel" },
        {
          text: "Импорттау",
          onPress: async () => {
            setIsImporting(true);
            try {
              const result = await DocumentPicker.getDocumentAsync({
                type: "application/json",
                copyToCacheDirectory: true,
              });

              if (result.canceled || !result.assets[0]) {
                setIsImporting(false);
                return;
              }

              const file = result.assets[0];
              const content = await FileSystem.readAsStringAsync(file.uri);
              const count = await importData(content);

              Alert.alert(
                "✅ Импорт аяқталды",
                `${count} публикация импортталды.`,
                [{ text: "OK", onPress: loadData }]
              );
            } catch (error) {
              console.error("❌ Импорт сәтсіз:", error);
              Alert.alert("Қате", "Деректерді импорттау мүмкін болмады");
            } finally {
              setIsImporting(false);
            }
          },
        },
      ]
    );
  };

  const handleClearData = () => {
    if (publications.length === 0) {
      Alert.alert("Тазалау мүмкін емес", "Деректер бос.");
      return;
    }

    Alert.alert(
      "⚠️ Барлық деректерді жою?",
      "Барлық публикациялар, іздеу тарихы және баптаулар жойылады. " +
        "Бұл әрекетті қайтару мүмкін емес.\n\n" +
        `Жойылатын публикациялар саны: ${publications.length}`,
      [
        { text: "Болдырмау", style: "cancel" },
        {
          text: "Барлығын жою",
          style: "destructive",
          onPress: async () => {
            try {
              await clearAllData();
              Alert.alert(
                "✅ Деректер жойылды",
                "Барлық деректер сәтті жойылды.",
                [{ text: "OK", onPress: loadData }]
              );
            } catch (error) {
              console.error("❌ Тазалау сәтсіз:", error);
              Alert.alert("Қате", "Деректерді тазалау мүмкін болмады");
            }
          },
        },
      ]
    );
  };

  // ==========================================================================
  // RENDER КӨМЕКШІЛЕРІ
  // ==========================================================================
  const renderStatCard = (
    icon: IconSymbolName,
    label: string,
    value: string | number,
    color: string = colors.tint
  ) => (
    <View
      style={[
        styles.statCard,
        { backgroundColor: colors.cardBackground, borderColor: colors.border },
      ]}
    >
      <View
        style={[
          styles.statIconWrapper,
          { backgroundColor: color + "18" },
        ]}
      >
        <IconSymbol name={icon as IconSymbolName} size={22} color={color} />
      </View>
      <Text style={[styles.statValue, { color: colors.text }]}>{value}</Text>
      <Text style={[styles.statLabel, { color: colors.icon }]}>{label}</Text>
    </View>
  );

  const renderBarChart = (
    data: Record<string, number>,
    title: string,
    icon: IconSymbolName,
    maxItems: number = 5,
    getColor?: (key: string) => string
  ) => {
    const entries = Object.entries(data)
      .sort(([, a], [, b]) => b - a)
      .slice(0, maxItems);

    if (entries.length === 0) {
      return (
        <View
          style={[
            styles.chartCard,
            { backgroundColor: colors.cardBackground, borderColor: colors.border },
          ]}
        >
          <View style={styles.chartHeader}>
            <IconSymbol name={icon as IconSymbolName} size={20} color={colors.tint} />
            <Text style={[styles.chartTitle, { color: colors.text }]}>{title}</Text>
          </View>
          <View style={styles.chartEmpty}>
            <IconSymbol name="tray" size={40} color={colors.icon} />
            <Text style={[styles.chartEmptyText, { color: colors.icon }]}>
              Деректер жоқ
            </Text>
          </View>
        </View>
      );
    }

    const maxValue = Math.max(...entries.map(([, v]) => v));

    return (
      <View
        style={[
          styles.chartCard,
          { backgroundColor: colors.cardBackground, borderColor: colors.border },
        ]}
      >
        <View style={styles.chartHeader}>
          <IconSymbol name={icon as IconSymbolName} size={20} color={colors.tint} />
          <Text style={[styles.chartTitle, { color: colors.text }]}>{title}</Text>
          <View style={[styles.chartBadge, { backgroundColor: colors.tint + "20" }]}>
            <Text style={[styles.chartBadgeText, { color: colors.tint }]}>
              {entries.length}
            </Text>
          </View>
        </View>

        <View style={styles.chartContainer}>
          {entries.map(([key, value], idx) => {
            const barColor = getColor ? getColor(key) : colors.tint;

            return (
              <View key={idx} style={styles.barContainer}>
                <View style={styles.barWrapper}>
                  <AnimatedBar
                    value={value}
                    maxValue={maxValue}
                    color={barColor}
                    delay={idx * 80}
                  />
                </View>
                <Text style={[styles.barValue, { color: colors.text }]}>
                  {value}
                </Text>
                <Text
                  style={[styles.barLabel, { color: colors.icon }]}
                  numberOfLines={1}
                >
                  {key}
                </Text>
              </View>
            );
          })}
        </View>
      </View>
    );
  };

  const renderTopList = (
    items: ReadonlyArray<{ keyword?: string; author?: string; count: number }>,
    title: string,
    icon: IconSymbolName
  ) => {
    if (items.length === 0) {
      return (
        <View
          style={[
            styles.listCard,
            { backgroundColor: colors.cardBackground, borderColor: colors.border },
          ]}
        >
          <View style={styles.listHeader}>
            <IconSymbol name={icon} size={20} color={colors.tint} />
            <Text style={[styles.listTitle, { color: colors.text }]}>{title}</Text>
          </View>
          <View style={styles.listEmpty}>
            <IconSymbol name="tray" size={40} color={colors.icon} />
            <Text style={[styles.listEmptyText, { color: colors.icon }]}>
              Деректер жоқ
            </Text>
          </View>
        </View>
      );
    }

    const maxCount = Math.max(...items.map((i) => i.count));

    return (
      <View
        style={[
          styles.listCard,
          { backgroundColor: colors.cardBackground, borderColor: colors.border },
        ]}
      >
        <View style={styles.listHeader}>
          <IconSymbol name={icon as IconSymbolName} size={20} color={colors.tint} />
          <Text style={[styles.listTitle, { color: colors.text }]}>{title}</Text>
          <View style={[styles.chartBadge, { backgroundColor: colors.tint + "20" }]}>
            <Text style={[styles.chartBadgeText, { color: colors.tint }]}>
              Топ {items.length}
            </Text>
          </View>
        </View>

        <View style={styles.listContainer}>
          {items.slice(0, 10).map((item, idx) => {
            const percentage = (item.count / maxCount) * 100;
            const label = item.keyword || item.author || "";
            const isFirst = idx === 0;

            return (
              <View
                key={idx}
                style={[
                  styles.listItem,
                  isFirst && { backgroundColor: colors.tint + "08", borderRadius: 10 },
                ]}
              >
                <View style={styles.listItemHeader}>
                  <View style={styles.listItemLeft}>
                    <View
                      style={[
                        styles.listItemRankBadge,
                        {
                          backgroundColor: isFirst
                            ? colors.tint
                            : colors.icon + "20",
                        },
                      ]}
                    >
                      <Text
                        style={[
                          styles.listItemRank,
                          {
                            color: isFirst ? "#FFFFFF" : colors.tint,
                          },
                        ]}
                      >
                        #{idx + 1}
                      </Text>
                    </View>
                    <Text
                      style={[
                        styles.listItemLabel,
                        { color: colors.text, fontWeight: isFirst ? "700" : "600" },
                      ]}
                      numberOfLines={1}
                    >
                      {label}
                    </Text>
                  </View>
                  <Text style={[styles.listItemCount, { color: colors.tint }]}>
                    {item.count}
                  </Text>
                </View>
                <ProgressBar
                  percentage={percentage}
                  color={colors.tint}
                  delay={idx * 60}
                />
              </View>
            );
          })}
        </View>
      </View>
    );
  };

  const renderMLStatus = () => {
    if (!mlStatus) return null;

    const models = [
      {
        name: "SciBERT",
        loaded: mlStatus.bert_classifier?.loaded ?? false,
        icon: "brain.head.profile",
      },
      {
        name: "KeyBERT",
        loaded: mlStatus.keybert?.loaded ?? false,
        icon: "tag.fill",
      },
      {
        name: "spaCy",
        loaded: mlStatus.spacy?.loaded ?? false,
        icon: "person.text.rectangle",
      },
      {
        name: "Embedder",
        loaded: mlStatus.embedder?.loaded ?? false,
        icon: "chart.bar.fill",
      },
      {
        name: "TF-IDF",
        loaded: mlStatus.fallback_tfidf?.loaded ?? false,
        icon: "function",
      },
    ];

    const loadedCount = models.filter((m) => m.loaded).length;
    const allLoaded = loadedCount === models.length;

    return (
      <View
        style={[
          styles.mlCard,
          { backgroundColor: colors.cardBackground, borderColor: colors.border },
        ]}
      >
        <View style={styles.mlHeader}>
          <IconSymbol name="server.rack" size={20} color={colors.tint} />
          <Text style={[styles.mlTitle, { color: colors.text }]}>
            ML Модельдері
          </Text>
          <View
            style={[
              styles.mlCountBadge,
              {
                backgroundColor: allLoaded ? "#10B981" + "20" : colors.tint + "20",
              },
            ]}
          >
            <IconSymbol
              name={allLoaded ? "checkmark.circle.fill" : "clock.fill"}
              size={12}
              color={allLoaded ? "#10B981" : colors.tint}
            />
            <Text
              style={[
                styles.mlCountText,
                { color: allLoaded ? "#10B981" : colors.tint },
              ]}
            >
              {loadedCount}/{models.length}
            </Text>
          </View>
        </View>

        <View style={styles.mlGrid}>
          {models.map((model, idx) => (
            <View
              key={idx}
              style={[
                styles.mlModelCard,
                {
                  backgroundColor: model.loaded
                    ? colors.tint + "15"
                    : colors.icon + "08",
                  borderColor: model.loaded
                    ? colors.tint + "40"
                    : colors.border,
                },
              ]}
            >
              <View
                style={[
                  styles.mlModelIconWrapper,
                  {
                    backgroundColor: model.loaded
                      ? colors.tint + "25"
                      : colors.icon + "15",
                  },
                ]}
              >
                <IconSymbol
                  name={model.icon as IconSymbolName}
                  size={20}
                  color={model.loaded ? colors.tint : colors.icon}
                />
              </View>
              <Text
                style={[
                  styles.mlModelName,
                  { color: model.loaded ? colors.tint : colors.icon },
                ]}
                numberOfLines={1}
              >
                {model.name}
              </Text>
              <IconSymbol
                name={model.loaded ? "checkmark.circle.fill" : "xmark.circle.fill"}
                size={14}
                color={model.loaded ? "#10B981" : colors.icon}
              />
            </View>
          ))}
        </View>
      </View>
    );
  };

  // ==========================================================================
  // ЖҮКТЕЛУ КҮЙІ
  // ==========================================================================
  if (loading) {
    return (
      <SafeAreaView
        style={{ flex: 1, backgroundColor: colors.background }}
        edges={["top", "left", "right"]}
      >
        <View style={styles.centerContainer}>
          <ActivityIndicator size="large" color={colors.tint} />
          <Text style={[styles.loadingText, { color: colors.icon }]}>
            Аналитика жүктелуде...
          </Text>
        </View>
      </SafeAreaView>
    );
  }

  if (!stats) {
    return (
      <SafeAreaView
        style={{ flex: 1, backgroundColor: colors.background }}
        edges={["top", "left", "right"]}
      >
        <View style={styles.centerContainer}>
          <IconSymbol
            name="exclamationmark.triangle.fill"
            size={60}
            color={colors.icon}
          />
          <Text style={[styles.errorText, { color: colors.text }]}>
            Аналитиканы жүктеу мүмкін болмады
          </Text>
          <TouchableOpacity
            style={[
              styles.retryButton,
              { backgroundColor: colors.tint },
            ]}
            onPress={loadData}
          >
            <Text style={[styles.retryButtonText, { color: "#FFFFFF" }]}>
              Қайта көру
            </Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    );
  }

  // ==========================================================================
  // RENDER
  // ==========================================================================
  const favoriteCount = publications.filter((p) => p.isFavorite).length;
  const syncedCount = publications.filter((p) => p.serverId !== undefined).length;

  return (
    <SafeAreaView
      style={{ flex: 1, backgroundColor: colors.background }}
      edges={["top", "left", "right"]}
    >
      <ScrollView
        style={styles.container}
        contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={onRefresh}
            tintColor={colors.tint}
          />
        }
      >
        {/* Тақырып */}
        <Animated.View
          style={[
            styles.header,
            { opacity: fadeAnim, transform: [{ translateY: slideAnim }] },
          ]}
        >
          <Text style={[styles.headerTitle, { color: colors.text }]}>
            Аналитика
          </Text>
          <Text style={[styles.headerSubtitle, { color: colors.icon }]}>
            Кітапханаңыздың статистикасы
          </Text>
        </Animated.View>

        {/* Шолу статистикасы */}
        <Animated.View
          style={[
            styles.statsGrid,
            { opacity: fadeAnim, transform: [{ translateY: slideAnim }] },
          ]}
        >
          {renderStatCard(
            "books.vertical.fill",
            "Барлық публикациялар",
            stats.total,
            colors.tint
          )}
          {renderStatCard(
            "star.fill",
            "Таңдаулы", // ✅ "Избранное" емес
            favoriteCount,
            "#F59E0B"
          )}
          {renderStatCard(
            "cloud.fill",
            "Синхрондалған",
            syncedCount,
            "#10B981"
          )}
          {renderStatCard(
            "chart.bar.fill",
            "Орташа сенімділік",
            stats.averageConfidence
              ? formatConfidence(stats.averageConfidence)
              : "—",
            "#8B5CF6"
          )}
        </Animated.View>

        {/* Сақтау туралы ақпарат */}
        <Animated.View
          style={[
            styles.storageCard,
            {
              opacity: fadeAnim,
              backgroundColor: colors.cardBackground,
              borderColor: colors.border,
            },
          ]}
        >
          <View
            style={[styles.storageIconWrapper, { backgroundColor: colors.tint + "18" }]}
          >
            <IconSymbol name="internaldrive.fill" size={18} color={colors.tint} />
          </View>
          <View style={styles.storageContent}>
            <Text style={[styles.storageLabel, { color: colors.icon }]}>
              Сақтау орны
            </Text>
            <Text style={[styles.storageText, { color: colors.text }]}>
              {(storageSize / 1024 / 1024).toFixed(2)} MB
            </Text>
          </View>
        </Animated.View>

        {/* Диаграммалар */}
        <Animated.View style={{ opacity: fadeAnim }}>
          {renderBarChart(
            stats.byCategory,
            "Категориялар бойынша",
            "tag.fill",
            6,
            getCategoryColor
          )}

          {renderBarChart(stats.byYear, "Жылдар бойынша", "calendar", 6)}

          {renderBarChart(
            stats.byLanguage,
            "Тілдер бойынша",
            "globe",
            6,
            (lang) => {
              const langColors: Record<string, string> = {
                en: "#3B82F6",
                ru: "#EF4444",
                kk: "#10B981",
                de: "#F59E0B",
                fr: "#8B5CF6",
                es: "#F97316",
                zh: "#EC4899",
                ja: "#14B8A6",
              };
              return langColors[lang] || colors.tint;
            }
          )}

          {renderBarChart(stats.byType, "Файл түрі бойынша", "doc.fill", 4)}
        </Animated.View>

        {/* Топ тізімдер */}
        <Animated.View style={{ opacity: fadeAnim }}>
          {renderTopList(stats.topKeywords, "Топ кілт сөздер", "tag.fill")}
          {renderTopList(stats.topAuthors, "Топ авторлар", "person.fill")}
        </Animated.View>

        {/* ML Мәртебесі */}
        {serverAvailable && mlStatus && (
          <Animated.View style={{ opacity: fadeAnim }}>
            {renderMLStatus()}
          </Animated.View>
        )}

        {/* Сервер мәртебесі */}
        <Animated.View
          style={[
            styles.serverCard,
            {
              opacity: fadeAnim,
              backgroundColor: serverAvailable ? "#10B981" + "15" : "#EF4444" + "15",
              borderColor: serverAvailable ? "#10B981" + "40" : "#EF4444" + "40",
            },
          ]}
        >
          <IconSymbol
            name={serverAvailable ? "checkmark.circle.fill" : "xmark.circle.fill"}
            size={24}
            color={serverAvailable ? "#10B981" : "#EF4444"}
          />
          <Text
            style={[
              styles.serverText,
              { color: serverAvailable ? "#10B981" : "#EF4444" },
            ]}
          >
            {serverAvailable ? "Сервер қолжетімді" : "Сервер қолжетімсіз"}
          </Text>
        </Animated.View>

        {/* Әрекеттер */}
        <Animated.View
          style={[
            styles.actionsContainer,
            { opacity: fadeAnim, transform: [{ translateY: slideAnim }] },
          ]}
        >
          <Text style={[styles.actionsTitle, { color: colors.text }]}>
            Әрекеттер
          </Text>

          <TouchableOpacity
            style={[
              styles.actionButton,
              { backgroundColor: colors.cardBackground, borderColor: colors.border },
              (isExporting || publications.length === 0) && styles.actionButtonDisabled,
            ]}
            onPress={handleExportData}
            disabled={isExporting || publications.length === 0}
          >
            <View
              style={[
                styles.actionIconWrapper,
                { backgroundColor: colors.tint + "18" },
              ]}
            >
              {isExporting ? (
                <ActivityIndicator size="small" color={colors.tint} />
              ) : (
                <IconSymbol
                  name="square.and.arrow.up"
                  size={18}
                  color={colors.tint}
                />
              )}
            </View>
            <Text style={[styles.actionButtonText, { color: colors.text }]}>
              Деректерді экспорттау
            </Text>
            <IconSymbol name="chevron.right" size={18} color={colors.icon} />
          </TouchableOpacity>

          <TouchableOpacity
            style={[
              styles.actionButton,
              { backgroundColor: colors.cardBackground, borderColor: colors.border },
              isImporting && styles.actionButtonDisabled,
            ]}
            onPress={handleImportData}
            disabled={isImporting}
          >
            <View
              style={[
                styles.actionIconWrapper,
                { backgroundColor: colors.tint + "18" },
              ]}
            >
              {isImporting ? (
                <ActivityIndicator size="small" color={colors.tint} />
              ) : (
                <IconSymbol
                  name="square.and.arrow.down"
                  size={18}
                  color={colors.tint}
                />
              )}
            </View>
            <Text style={[styles.actionButtonText, { color: colors.text }]}>
              Деректерді импорттау
            </Text>
            <IconSymbol name="chevron.right" size={18} color={colors.icon} />
          </TouchableOpacity>

          <TouchableOpacity
            style={[
              styles.actionButton,
              {
                backgroundColor: colors.cardBackground,
                borderColor: "#EF4444" + "40",
              },
              publications.length === 0 && styles.actionButtonDisabled,
            ]}
            onPress={handleClearData}
            disabled={publications.length === 0}
          >
            <View
              style={[styles.actionIconWrapper, { backgroundColor: "#EF4444" + "18" }]}
            >
              <IconSymbol name="trash.fill" size={18} color="#EF4444" />
            </View>
            <Text style={[styles.actionButtonText, { color: "#EF4444" }]}>
              Барлық деректерді жою
            </Text>
            <IconSymbol name="chevron.right" size={18} color={colors.icon} />
          </TouchableOpacity>
        </Animated.View>

        {/* Бос күй */}
        {stats.total === 0 && (
          <View style={styles.emptyState}>
            <IconSymbol name="chart.bar.fill" size={60} color={colors.icon} />
            <Text style={[styles.emptyTitle, { color: colors.text }]}>
              Аналитика үшін деректер жоқ
            </Text>
            <Text style={[styles.emptyText, { color: colors.icon }]}>
              Статистиканы көру үшін басты экранда бірінші публикацияны жүктеңіз
            </Text>
          </View>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

// ============================================================================
// СТИЛЬДЕР
// ============================================================================

const styles = StyleSheet.create({
  container: { flex: 1 },
  scrollContent: {
    padding: CONTAINER_PADDING,
    paddingBottom: 40,
  },
  centerContainer: {
    flex: 1,
    justifyContent: "center",
    alignItems: "center",
    padding: 24,
  },
  loadingText: { marginTop: 16, fontSize: 16, fontWeight: "500" },
  errorText: { fontSize: 18, fontWeight: "600", marginTop: 16, textAlign: "center" },
  retryButton: {
    marginTop: 20,
    paddingHorizontal: 24,
    paddingVertical: 12,
    borderRadius: 12,
  },
  retryButtonText: { fontSize: 15, fontWeight: "600" },

  // Тақырып
  header: {
    marginBottom: 24,
  },
  headerTitle: { fontSize: 32, fontWeight: "800", letterSpacing: -0.5 },
  headerSubtitle: { fontSize: 15, marginTop: 4, fontWeight: "500" },

  // Статистика grid
  statsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: STAT_CARD_GAP,
    marginBottom: 16,
  },
  statCard: {
    flex: 1,
    // ✅ Дұрыс minWidth есептеу
    minWidth: (SCREEN_WIDTH - CONTAINER_PADDING * 2 - STAT_CARD_GAP) / 2,
    alignItems: "center",
    padding: 16,
    borderRadius: 16,
    borderWidth: 1,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 12,
    elevation: 3,
  },
  statIconWrapper: {
    width: 48,
    height: 48,
    borderRadius: 24,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 12,
  },
  statValue: { fontSize: 26, fontWeight: "800", marginBottom: 4 },
  statLabel: {
    fontSize: 12,
    fontWeight: "600",
    textAlign: "center",
    lineHeight: 16,
  },

  // Сақтау карточкасы
  storageCard: {
    flexDirection: "row",
    alignItems: "center",
    padding: 14,
    borderRadius: 14,
    borderWidth: 1,
    marginBottom: 16,
    gap: 12,
  },
  storageIconWrapper: {
    width: 40,
    height: 40,
    borderRadius: 20,
    alignItems: "center",
    justifyContent: "center",
  },
  storageContent: {
    flex: 1,
  },
  storageLabel: { fontSize: 12, fontWeight: "600", marginBottom: 2 },
  storageText: { fontSize: 16, fontWeight: "800" },

  // Диаграмма карточкасы
  chartCard: {
    borderRadius: 18,
    padding: 16,
    borderWidth: 1,
    marginBottom: 16,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 12,
    elevation: 3,
  },
  chartHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 16,
    gap: 8,
  },
  chartTitle: { fontSize: 16, fontWeight: "700", flex: 1 },
  chartBadge: {
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 10,
  },
  chartBadgeText: { fontSize: 11, fontWeight: "800" },
  chartContainer: {
    flexDirection: "row",
    justifyContent: "space-around",
    alignItems: "flex-end",
    height: CHART_HEIGHT + 50,
  },
  barContainer: {
    alignItems: "center",
    flex: 1,
    paddingHorizontal: 4,
  },
  barWrapper: {
    width: BAR_WIDTH,
    height: CHART_HEIGHT,
    justifyContent: "flex-end",
    marginBottom: 8,
  },
  bar: {
    width: "100%",
    borderRadius: 6,
  },
  barValue: { fontSize: 12, fontWeight: "700", marginBottom: 4 },
  barLabel: {
    fontSize: 10,
    fontWeight: "600",
    textAlign: "center",
    maxWidth: BAR_WIDTH + 12,
  },
  chartEmpty: {
    alignItems: "center",
    paddingVertical: 48,
    gap: 12,
  },
  chartEmptyText: { fontSize: 14, fontWeight: "500" },

  // Тізім карточкасы
  listCard: {
    borderRadius: 18,
    padding: 16,
    borderWidth: 1,
    marginBottom: 16,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 12,
    elevation: 3,
  },
  listHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 16,
    gap: 8,
  },
  listTitle: { fontSize: 16, fontWeight: "700", flex: 1 },
  listContainer: {
    gap: 8,
  },
  listItem: {
    padding: 10,
    gap: 8,
  },
  listItemHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  listItemLeft: {
    flexDirection: "row",
    alignItems: "center",
    flex: 1,
    gap: 10,
    marginRight: 12,
  },
  listItemRankBadge: {
    width: 32,
    height: 32,
    borderRadius: 10,
    alignItems: "center",
    justifyContent: "center",
  },
  listItemRank: {
    fontSize: 12,
    fontWeight: "800",
  },
  listItemLabel: {
    fontSize: 14,
    flex: 1,
  },
  listItemCount: {
    fontSize: 14,
    fontWeight: "800",
    minWidth: 32,
    textAlign: "right",
  },
  progressBarContainer: {
    height: 6,
    backgroundColor: "rgba(0,0,0,0.05)",
    borderRadius: 3,
    overflow: "hidden",
  },
  progressBar: {
    height: "100%",
    borderRadius: 3,
  },
  listEmpty: {
    alignItems: "center",
    paddingVertical: 48,
    gap: 12,
  },
  listEmptyText: { fontSize: 14, fontWeight: "500" },

  // ML карточкасы
  mlCard: {
    borderRadius: 18,
    padding: 16,
    borderWidth: 1,
    marginBottom: 16,
    shadowColor: "#000",
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.06,
    shadowRadius: 12,
    elevation: 3,
  },
  mlHeader: {
    flexDirection: "row",
    alignItems: "center",
    marginBottom: 16,
    gap: 8,
  },
  mlTitle: { fontSize: 16, fontWeight: "700", flex: 1 },
  mlCountBadge: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 12,
    gap: 4,
  },
  mlCountText: { fontSize: 12, fontWeight: "800" },
  mlGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 10,
  },
  mlModelCard: {
    flex: 1,
    // ✅ Дұрыс minWidth (3 модель қатар)
    minWidth: (SCREEN_WIDTH - CONTAINER_PADDING * 2 - 32 - 10 * 2) / 3,
    alignItems: "center",
    padding: 12,
    borderRadius: 14,
    borderWidth: 1,
    gap: 6,
  },
  mlModelIconWrapper: {
    width: 40,
    height: 40,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 2,
  },
  mlModelName: {
    fontSize: 11,
    fontWeight: "700",
    textAlign: "center",
  },

  // Сервер карточкасы
  serverCard: {
    flexDirection: "row",
    alignItems: "center",
    padding: 14,
    borderRadius: 14,
    borderWidth: 1,
    marginBottom: 16,
    gap: 10,
  },
  serverText: { fontSize: 14, fontWeight: "700", flex: 1 },

  // Әрекеттер
  actionsContainer: {
    marginBottom: 16,
  },
  actionsTitle: {
    fontSize: 18,
    fontWeight: "700",
    marginBottom: 12,
  },
  actionButton: {
    flexDirection: "row",
    alignItems: "center",
    padding: 12,
    borderRadius: 14,
    borderWidth: 1,
    marginBottom: 10,
    gap: 12,
  },
  actionButtonDisabled: {
    opacity: 0.5,
  },
  actionIconWrapper: {
    width: 40,
    height: 40,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  actionButtonText: {
    fontSize: 15,
    fontWeight: "600",
    flex: 1,
  },

  // Бос күй
  emptyState: {
    alignItems: "center",
    paddingVertical: 60,
    paddingHorizontal: 40,
    gap: 8,
  },
  emptyTitle: {
    fontSize: 20,
    fontWeight: "700",
    marginTop: 16,
    textAlign: "center",
  },
  emptyText: {
    fontSize: 15,
    textAlign: "center",
    lineHeight: 22,
  },
});