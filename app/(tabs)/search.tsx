import { IconSymbol } from "@/components/ui/icon-symbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/use-color-scheme";
import {
  isServerAvailable,
  serverSemanticSearch,
  serverTextSearch,
  type SearchResult,
} from "@/services/backend-api";
import {
  clearSearchHistory,
  getPublicationByServerId,
  getSearchHistory,
  saveSearchHistory,
  searchPublications,
} from "@/services/publication-storage";
import type { Publication } from "@/types/publication";
import {
  formatAuthors,
  formatConfidence,
  getCategoryColor,
} from "@/types/publication";
import { router, useFocusEffect } from "expo-router";
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Animated,
  FlatList,
  Keyboard,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

// ============================================================================
// КОНСТАНТАЛАР
// ============================================================================
const DEBOUNCE_DELAY = 500;
const MIN_QUERY_LENGTH = 2;
const MAX_RESULTS = 15;

type SearchMode = "semantic" | "text";

// ============================================================================
// КӨМЕКШІ ФУНКЦИЯЛАР
// ============================================================================
/** Локальды публикацияны SearchResult пішіміне түрлендіру */
function publicationToSearchResult(pub: Publication): SearchResult {
  return {
    serverId: pub.serverId || 0,
    similarity: 0.5,
    title: pub.title,
    metadata: {
      title: pub.title,
      authors: [...pub.authors],
      keywords: [...pub.keywords],
      year: pub.year,
      language: pub.language,
      classification: pub.classification
        ? {
            label: pub.classification.label,
            confidence: pub.classification.confidence,
          }
        : undefined,
      num_references: pub.citationsCount,
      sections: [...pub.sections],
      references: [...pub.references],
      entities: [...pub.entities],
    },
  };
}

// ============================================================================
// КОМПОНЕНТ
// ============================================================================
export default function SearchScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? "light"];

  // ==========================================================================
  // STATE
  // ==========================================================================
  const [query, setQuery] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("semantic");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [localResults, setLocalResults] = useState<Publication[]>([]);
  const [loading, setLoading] = useState(false);
  const [searchHistory, setSearchHistory] = useState<string[]>([]);
  const [serverAvailable, setServerAvailable] = useState<boolean | null>(null);
  const [hasSearched, setHasSearched] = useState(false);
  const [searchDuration, setSearchDuration] = useState<number | null>(null);

  // ==========================================================================
  // АНИМАЦИЯЛАР
  // ==========================================================================
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // ==========================================================================
  // БАСТАПҚЫ ЖҮКТЕУ
  // ==========================================================================
  const checkServer = useCallback(async () => {
    try {
      const available = await isServerAvailable();
      setServerAvailable(available);
      if (!available) setSearchMode("text");
    } catch (error) {
      console.error("❌ Серверді тексеру сәтсіз:", error);
      setServerAvailable(false);
      setSearchMode("text");
    }
  }, []);

  const loadHistory = useCallback(async () => {
    try {
      const history = await getSearchHistory();
      setSearchHistory(history);
    } catch (error) {
      console.error("❌ Тарихты жүктеу сәтсіз:", error);
    }
  }, []);

  useEffect(() => {
    checkServer();
    loadHistory();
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
  }, []);

  useFocusEffect(
    useCallback(() => {
      loadHistory();
      checkServer();
    }, [loadHistory, checkServer])
  );

  // ==========================================================================
  // ІЗДЕУ ЛОГИКАСЫ
  // ==========================================================================
  const performSearch = useCallback(
    async (searchQuery: string) => {
      const trimmed = searchQuery.trim();
      if (trimmed.length < MIN_QUERY_LENGTH) {
        setResults([]);
        setLocalResults([]);
        setHasSearched(false);
        return;
      }

      setLoading(true);
      setHasSearched(true);
      const startTime = Date.now();

      try {
        let newResults: SearchResult[] = [];
        let newLocal: Publication[] = [];

        if (searchMode === "semantic" && serverAvailable) {
          newResults = await serverSemanticSearch(trimmed, MAX_RESULTS);
          // Локальды көшірмелерді жүктеу
          const copies = await Promise.all(
            newResults.map((r) => getPublicationByServerId(r.serverId))
          );
          newLocal = copies.filter((p): p is Publication => p !== null);
        } else {
          // Мәтінді іздеу: серверден + локальды
          if (serverAvailable) {
            try {
              const server = await serverTextSearch(trimmed, MAX_RESULTS);
              newResults = server.map((pub) => ({
                serverId: pub.id,
                similarity: 0.5,
                title: pub.title,
                metadata: pub.metadata,
              }));
            } catch {
              console.warn("⚠️ Серверде мәтінді іздеу сәтсіз");
            }
          }
          // Локальды іздеу
          const local = await searchPublications({ query: trimmed });
          newLocal = local.slice(0, MAX_RESULTS);
          // Егер сервер нәтиже бермесе, локальды нәтижелерді SearchResult-ке айналдырып көрсету
          if (newResults.length === 0 && newLocal.length > 0) {
            newResults = newLocal.map(publicationToSearchResult);
          }
        }

        setResults(newResults);
        setLocalResults(newLocal);

        // Тарихқа сақтау
        const updatedHistory = await saveSearchHistory(trimmed);
        setSearchHistory(updatedHistory);
      } catch (error) {
        console.error("❌ Іздеу сәтсіз:", error);
        Alert.alert("Іздеу қатесі", "Іздеуді орындау мүмкін болмады.");
        setResults([]);
        setLocalResults([]);
      } finally {
        setLoading(false);
        setSearchDuration(Date.now() - startTime);
      }
    },
    [searchMode, serverAvailable]
  );

  // Debounce іздеу
  useEffect(() => {
    if (query.trim().length < MIN_QUERY_LENGTH) {
      setResults([]);
      setLocalResults([]);
      setHasSearched(false);
      return;
    }
    const timer = setTimeout(() => performSearch(query), DEBOUNCE_DELAY);
    return () => clearTimeout(timer);
  }, [query, performSearch]);

  // ==========================================================================
  // ӘРЕКЕТТЕР
  // ==========================================================================
  const handleHistoryItemClick = (historyQuery: string) => {
    setQuery(historyQuery);
    Keyboard.dismiss();
  };

  const handleClearHistory = () => {
    Alert.alert("Тарихты тазалау?", "Барлық іздеу сұраныстары жойылады.", [
      { text: "Болдырмау", style: "cancel" },
      {
        text: "Тазалау",
        style: "destructive",
        onPress: async () => {
          await clearSearchHistory();
          setSearchHistory([]);
        },
      },
    ]);
  };

  const handleResultPress = async (result: SearchResult) => {
    const localPub = await getPublicationByServerId(result.serverId);
    if (localPub) {
      router.push(`/details/${localPub.id}`);
    } else {
      Alert.alert(
        "Публикация серверде",
        "Бұл публикация әлі локальды сақталмаған.",
        [{ text: "OK" }]
      );
    }
  };

  const handleModeSwitch = (mode: SearchMode) => {
    if (mode === "semantic" && !serverAvailable) {
      Alert.alert(
        "Сервер қолжетімсіз",
        "Семантикалық іздеу серверге қосылуды талап етеді."
      );
      return;
    }
    setSearchMode(mode);
    if (query.trim().length >= MIN_QUERY_LENGTH) performSearch(query);
  };

  // ==========================================================================
  // UI КОМПОНЕНТТЕРІ
  // ==========================================================================
  const renderModeSwitcher = () => (
    <View style={[styles.modeSwitcher, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
      <TouchableOpacity
        style={[styles.modeButton, searchMode === "semantic" && { backgroundColor: colors.tint }]}
        onPress={() => handleModeSwitch("semantic")}
      >
        <IconSymbol name="sparkles" size={16} color={searchMode === "semantic" ? "#fff" : colors.text} />
        <Text style={[styles.modeButtonText, { color: searchMode === "semantic" ? "#fff" : colors.text }]}>
          Семантикалық
        </Text>
      </TouchableOpacity>
      <TouchableOpacity
        style={[styles.modeButton, searchMode === "text" && { backgroundColor: colors.tint }]}
        onPress={() => handleModeSwitch("text")}
      >
        <IconSymbol name="text.magnifyingglass" size={16} color={searchMode === "text" ? "#fff" : colors.text} />
        <Text style={[styles.modeButtonText, { color: searchMode === "text" ? "#fff" : colors.text }]}>
          Мәтіндік
        </Text>
      </TouchableOpacity>
    </View>
  );

  const renderSearchInfo = () => {
    if (!hasSearched || loading) return null;
    const total = searchMode === "semantic" ? results.length : localResults.length;
    return (
      <View style={styles.searchInfo}>
        <Text style={[styles.searchInfoText, { color: colors.icon }]}>
          Табылды: <Text style={{ color: colors.tint, fontWeight: "700" }}>{total}</Text> нәтиже
          {searchDuration !== null && ` • ${searchDuration}мс`}
        </Text>
        <View style={[styles.modeBadge, { backgroundColor: colors.tint + "20" }]}>
          <IconSymbol name={searchMode === "semantic" ? "sparkles" : "text.magnifyingglass"} size={10} color={colors.tint} />
          <Text style={[styles.modeBadgeText, { color: colors.tint }]}>
            {searchMode === "semantic" ? "Semantic" : "Text"}
          </Text>
        </View>
      </View>
    );
  };

  const renderHistory = () => {
    if (searchHistory.length === 0 || query.length > 0) return null;
    return (
      <View style={styles.historySection}>
        <View style={styles.historyHeader}>
          <Text style={[styles.historyTitle, { color: colors.text }]}>Іздеу тарихы</Text>
          <TouchableOpacity onPress={handleClearHistory}>
            <Text style={[styles.clearHistoryText, { color: colors.tint }]}>Тазалау</Text>
          </TouchableOpacity>
        </View>
        <FlatList
          data={searchHistory}
          keyExtractor={(_, idx) => `h_${idx}`}
          renderItem={({ item }) => (
            <TouchableOpacity
              style={[styles.historyChip, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}
              onPress={() => handleHistoryItemClick(item)}
            >
              <IconSymbol name="clock" size={12} color={colors.icon} />
              <Text style={[styles.historyChipText, { color: colors.text }]} numberOfLines={1}>{item}</Text>
            </TouchableOpacity>
          )}
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.historyList}
        />
      </View>
    );
  };

  const renderResultCard = ({ item, index }: { item: SearchResult; index: number }) => {
    const localPub = localResults.find((p) => p.serverId === item.serverId);
    const category = localPub?.category || item.metadata?.classification?.label;
    const categoryColor = getCategoryColor(category, colors.tint);
    const similarity = item.similarity;

    return (
      <TouchableOpacity
        style={[styles.resultCard, { backgroundColor: colors.cardBackground, borderColor: colors.border, borderLeftColor: categoryColor, borderLeftWidth: 4 }]}
        onPress={() => handleResultPress(item)}
        activeOpacity={0.7}
      >
        <View style={styles.resultHeader}>
          <View style={styles.rankBadge}>
            <Text style={[styles.rankText, { color: colors.tint }]}>#{index + 1}</Text>
          </View>
          {searchMode === "semantic" && (
            <View style={styles.similarityContainer}>
              <View style={[styles.similarityBar, { backgroundColor: colors.border }]}>
                <View style={[styles.similarityBarFill, { backgroundColor: similarity >= 0.8 ? "#10B981" : similarity >= 0.6 ? "#F59E0B" : colors.icon, width: `${Math.round(similarity * 100)}%` }]} />
              </View>
              <Text style={[styles.similarityText, { color: similarity >= 0.8 ? "#10B981" : similarity >= 0.6 ? "#F59E0B" : colors.icon }]}>
                {Math.round(similarity * 100)}%
              </Text>
            </View>
          )}
          {localPub?.isFavorite && <IconSymbol name="star.fill" size={16} color="#F59E0B" />}
        </View>
        <Text style={[styles.resultTitle, { color: colors.text }]} numberOfLines={2}>
          {item.title || item.metadata?.title || "Атаусыз"}
        </Text>
        {item.metadata?.authors && item.metadata.authors.length > 0 && (
          <Text style={[styles.resultAuthors, { color: colors.icon }]} numberOfLines={1}>
            {formatAuthors(item.metadata.authors, 3)}
          </Text>
        )}
        <View style={styles.resultMeta}>
          {item.metadata?.year && <MetaItem icon="calendar" text={String(item.metadata.year)} colors={colors} />}
          {item.metadata?.language && <MetaItem icon="globe" text={item.metadata.language.toUpperCase()} colors={colors} />}
          {item.metadata?.num_references !== undefined && <MetaItem icon="quote.opening" text={String(item.metadata.num_references)} colors={colors} />}
          {localPub && <MetaItem icon="checkmark.circle.fill" text="Сақталған" colors={colors} tint />}
        </View>
        {category && (
          <View style={[styles.categoryBadge, { backgroundColor: categoryColor + "20" }]}>
            <Text style={[styles.categoryBadgeText, { color: categoryColor }]}>
              {category}
              {item.metadata?.classification?.confidence && ` • ${formatConfidence(item.metadata.classification.confidence)}`}
            </Text>
          </View>
        )}
        {item.metadata?.keywords && item.metadata.keywords.length > 0 && (
          <View style={styles.keywordsContainer}>
            {item.metadata.keywords.slice(0, 3).map((kw, idx) => (
              <View key={idx} style={[styles.keywordBadge, { backgroundColor: colors.tint + "15" }]}>
                <Text style={[styles.keywordText, { color: colors.tint }]} numberOfLines={1}>{kw}</Text>
              </View>
            ))}
          </View>
        )}
      </TouchableOpacity>
    );
  };

  const MetaItem = ({ icon, text, colors, tint }: { icon: string; text: string; colors: any; tint?: boolean }) => (
    <View style={[styles.metaItem, { backgroundColor: tint ? colors.tint + "15" : colors.icon + "10" }]}>
      <IconSymbol name={icon as any} size={11} color={tint ? colors.tint : colors.icon} />
      <Text style={[styles.metaText, { color: tint ? colors.tint : colors.icon }]}>{text}</Text>
    </View>
  );

  const renderSkeletonCard = (index: number) => (
    <View key={`skel_${index}`} style={[styles.resultCard, { backgroundColor: colors.cardBackground, borderColor: colors.border, opacity: 0.6 }]}>
      <View style={styles.skeletonRow}>
        <View style={[styles.skeletonBox, { width: 40, height: 20, backgroundColor: colors.border }]} />
        <View style={[styles.skeletonBox, { width: 60, height: 20, backgroundColor: colors.border }]} />
      </View>
      <View style={[styles.skeletonBox, { width: "90%", height: 20, marginTop: 10, backgroundColor: colors.border }]} />
      <View style={[styles.skeletonBox, { width: "70%", height: 20, marginTop: 8, backgroundColor: colors.border }]} />
      <View style={[styles.skeletonBox, { width: "50%", height: 16, marginTop: 10, backgroundColor: colors.border }]} />
    </View>
  );

  const renderEmptyState = () => {
    if (loading) return null;
    if (query.trim().length < MIN_QUERY_LENGTH) {
      return (
        <View style={styles.emptyState}>
          <IconSymbol name={searchMode === "semantic" ? "sparkles" : "magnifyingglass"} size={60} color={colors.icon} />
          <Text style={[styles.emptyTitle, { color: colors.text }]}>
            {searchMode === "semantic" ? "Семантикалық іздеу" : "Мәтіндік іздеу"}
          </Text>
          <Text style={[styles.emptyText, { color: colors.icon }]}>
            {searchMode === "semantic"
              ? "Мағынасы бойынша мақалаларды табыңыз, тек кілт сөздер бойынша ғана емес."
              : "Кітапханаңыздан атауы, авторы немесе кілт сөздері бойынша іздеңіз"}
          </Text>
        </View>
      );
    }
    if (hasSearched && results.length === 0 && localResults.length === 0) {
      return (
        <View style={styles.emptyState}>
          <IconSymbol name="magnifyingglass" size={60} color={colors.icon} />
          <Text style={[styles.emptyTitle, { color: colors.text }]}>Ештеңе табылмады</Text>
          <Text style={[styles.emptyText, { color: colors.icon }]}>
            "{query}" сұранысы бойынша ештеңе табылмады.
          </Text>
        </View>
      );
    }
    return null;
  };

  // ==========================================================================
  // НЕГІЗГІ RENDER
  // ==========================================================================
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "left", "right"]}>
      <View style={styles.container}>
        <Animated.View style={[styles.header, { opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}>
          <Text style={[styles.headerTitle, { color: colors.text }]}>Іздеу</Text>
        </Animated.View>

        <Animated.View style={[styles.searchContainer, { opacity: fadeAnim, borderColor: query.length > 0 ? colors.tint : colors.border, backgroundColor: colors.cardBackground }]}>
          <IconSymbol name="magnifyingglass" size={20} color={query.length > 0 ? colors.tint : colors.icon} />
          <TextInput
            style={[styles.searchInput, { color: colors.text }]}
            placeholder={searchMode === "semantic" ? "Мағынасы бойынша сипаттаңыз..." : "Атауы, авторы, кілт сөздер..."}
            placeholderTextColor={colors.icon}
            value={query}
            onChangeText={setQuery}
            autoCapitalize="none"
            autoCorrect={false}
            returnKeyType="search"
            onSubmitEditing={() => {
              if (query.trim().length >= MIN_QUERY_LENGTH) {
                performSearch(query);
                Keyboard.dismiss();
              }
            }}
          />
          {loading ? (
            <ActivityIndicator size="small" color={colors.tint} />
          ) : query.length > 0 ? (
            <TouchableOpacity onPress={() => setQuery("")}>
              <IconSymbol name="xmark.circle.fill" size={20} color={colors.icon} />
            </TouchableOpacity>
          ) : null}
        </Animated.View>

        <Animated.View style={{ opacity: fadeAnim }}>
          {renderModeSwitcher()}
          {renderSearchInfo()}
          {renderHistory()}
        </Animated.View>

        <FlatList
          data={loading ? Array(3).fill(null) : searchMode === "semantic" ? results : localResults.map(publicationToSearchResult)}
          keyExtractor={(item, index) => item?.serverId?.toString() || `skeleton_${index}`}
          renderItem={({ item, index }) =>
            loading ? renderSkeletonCard(index) : renderResultCard({ item, index })
          }
          contentContainerStyle={styles.listContent}
          showsVerticalScrollIndicator={false}
          ListEmptyComponent={renderEmptyState}
          keyboardShouldPersistTaps="handled"
        />
      </View>
    </SafeAreaView>
  );
}

// ============================================================================
// СТИЛЬДЕР
// ============================================================================
const styles = StyleSheet.create({
  container: { flex: 1 },
  header: { paddingHorizontal: 20, paddingTop: 16, paddingBottom: 8 },
  headerTitle: { fontSize: 28, fontWeight: "800" },
  searchContainer: {
    flexDirection: "row", alignItems: "center", marginHorizontal: 20,
    marginBottom: 12, paddingHorizontal: 14, paddingVertical: 12,
    borderRadius: 14, borderWidth: 2, gap: 10,
  },
  searchInput: { flex: 1, fontSize: 16, padding: 0 },
  modeSwitcher: {
    flexDirection: "row", marginHorizontal: 20, marginBottom: 12,
    padding: 4, borderRadius: 14, borderWidth: 1, gap: 4,
  },
  modeButton: {
    flex: 1, flexDirection: "row", alignItems: "center",
    justifyContent: "center", paddingVertical: 10, borderRadius: 10, gap: 6,
  },
  modeButtonText: { fontSize: 13, fontWeight: "700" },
  searchInfo: {
    flexDirection: "row", alignItems: "center", justifyContent: "space-between",
    marginHorizontal: 20, marginBottom: 12,
  },
  searchInfoText: { fontSize: 13, fontWeight: "600" },
  modeBadge: { flexDirection: "row", alignItems: "center", paddingHorizontal: 10, paddingVertical: 4, borderRadius: 10, gap: 4 },
  modeBadgeText: { fontSize: 11, fontWeight: "700" },
  historySection: { marginBottom: 16 },
  historyHeader: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    marginHorizontal: 20, marginBottom: 10,
  },
  historyTitle: { fontSize: 14, fontWeight: "700" },
  clearHistoryText: { fontSize: 13, fontWeight: "600" },
  historyList: { paddingHorizontal: 20, gap: 8 },
  historyChip: {
    flexDirection: "row", alignItems: "center", paddingHorizontal: 14,
    paddingVertical: 8, borderRadius: 16, borderWidth: 1, gap: 6, marginRight: 8,
  },
  historyChipText: { fontSize: 13, fontWeight: "600", maxWidth: 200 },
  listContent: { paddingHorizontal: 20, paddingBottom: 20 },
  resultCard: {
    borderRadius: 16, padding: 16, borderWidth: 1, marginBottom: 12,
    shadowColor: "#000", shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.05, shadowRadius: 12, elevation: 2,
  },
  resultHeader: { flexDirection: "row", alignItems: "center", marginBottom: 10, gap: 10 },
  rankBadge: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8, backgroundColor: "rgba(59,130,246,0.1)" },
  rankText: { fontSize: 12, fontWeight: "800" },
  similarityContainer: { flexDirection: "row", alignItems: "center", flex: 1, gap: 8 },
  similarityBar: { flex: 1, height: 6, borderRadius: 3, overflow: "hidden" },
  similarityBarFill: { height: "100%", borderRadius: 3 },
  similarityText: { fontSize: 12, fontWeight: "800", width: 40, textAlign: "right" },
  resultTitle: { fontSize: 16, fontWeight: "700", lineHeight: 22, marginBottom: 6 },
  resultAuthors: { fontSize: 14, lineHeight: 20, marginBottom: 8 },
  resultMeta: { flexDirection: "row", flexWrap: "wrap", gap: 10, marginBottom: 10 },
  metaItem: { flexDirection: "row", alignItems: "center", gap: 3 },
  metaText: { fontSize: 11, fontWeight: "600" },
  categoryBadge: { alignSelf: "flex-start", paddingHorizontal: 10, paddingVertical: 4, borderRadius: 10, marginBottom: 8 },
  categoryBadgeText: { fontSize: 12, fontWeight: "700" },
  keywordsContainer: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  keywordBadge: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8 },
  keywordText: { fontSize: 11, fontWeight: "600" },
  skeletonRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
  skeletonBox: { borderRadius: 6 },
  emptyState: { alignItems: "center", paddingVertical: 60, paddingHorizontal: 40 },
  emptyTitle: { fontSize: 20, fontWeight: "700", marginTop: 16, marginBottom: 8, textAlign: "center" },
  emptyText: { fontSize: 15, textAlign: "center", lineHeight: 22, marginBottom: 20 },
});