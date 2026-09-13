import { IconSymbol } from '@/components/ui/icon-symbol';
import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { clearSearchHistory, getSearchHistory, getStoredPublications, saveSearchHistory } from '@/services/publication-storage';
import { Publication } from '@/types/publication';
import { router, useFocusEffect } from 'expo-router';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
    ActivityIndicator,
    Alert,
    Animated,
    FlatList,
    RefreshControl,
    StyleSheet,
    Text,
    TextInput,
    TouchableOpacity,
    View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

// Тип публикации
// Компонент работает с уже нормализованными публикациями из shared storage.
// Все данные истории поиска теперь сохраняются в AsyncStorage.
const MAX_HISTORY = 5;

export default function SearchScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? 'light'];

  // Состояния
  const [publications, setPublications] = useState<Publication[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [results, setResults] = useState<Publication[]>([]);
  const [searchHistory, setSearchHistory] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [searching, setSearching] = useState(false);

  // Debounce timer
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Анимации
  const fadeAnim = useRef(new Animated.Value(0)).current;
  const slideAnim = useRef(new Animated.Value(30)).current;

  // Загрузка публикаций и истории (обёрнута в useCallback)
  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      setPublications(await getStoredPublications());
      const history = await getSearchHistory();
      setSearchHistory(history.slice(0, MAX_HISTORY));
    } catch (error) {
      console.error('Load search data error', error);
      Alert.alert('Қате', 'Деректерді жүктеу кезінде қате пайда болды');
    } finally {
      setLoading(false);
    }
  }, []);

  // Первоначальная загрузка и анимация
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
  }, [fadeAnim, loadData, slideAnim]);

  // Перезагружаем при фокусе экрана
  useFocusEffect(
    useCallback(() => {
      loadData();
    }, [loadData])
  );

  // Поиск с debounce при изменении searchQuery
  const performSearch = useCallback((query: string) => {
    const lowerQuery = query.toLowerCase();
    const filtered = publications.filter(
      (pub) =>
        pub.title.toLowerCase().includes(lowerQuery) ||
        pub.authors.join(' ').toLowerCase().includes(lowerQuery)
    );
    setResults(filtered);
    setSearching(false);
  }, [publications]);

  useEffect(() => {
    if (searchTimer.current) clearTimeout(searchTimer.current);

    if (searchQuery.trim() === '') {
      setResults([]);
      setSearching(false);
      return;
    }

    setSearching(true);
    searchTimer.current = setTimeout(() => {
      performSearch(searchQuery);
    }, 300);

    return () => {
      if (searchTimer.current) clearTimeout(searchTimer.current);
    };
  }, [searchQuery, performSearch]);

  // Сохранение запроса в историю
  const saveToHistory = async (query: string) => {
    if (!query.trim()) return;
    const saved = await saveSearchHistory(query);
    setSearchHistory(saved.slice(0, MAX_HISTORY));
  };

  // Обработка отправки поиска (нажатие Enter)
  const handleSubmit = () => {
    if (searchQuery.trim()) {
      saveToHistory(searchQuery.trim());
      performSearch(searchQuery);
    }
  };

  // Клик по элементу истории
  const handleHistoryItemPress = (query: string) => {
    setSearchQuery(query);
    saveToHistory(query);
    performSearch(query);
  };

  // Очистка истории
  const clearHistory = async () => {
    Alert.alert(
      'Тарихты тазалау',
      'Барлық іздеу сұраныстарын жойғыңыз келе ме?',
      [
        { text: 'Болдырмау', style: 'cancel' },
        {
          text: 'Тазалау',
          style: 'destructive',
          onPress: async () => {
            setSearchHistory([]);
            await clearSearchHistory();
          },
        },
      ]
    );
  };

  // Pull-to-refresh
  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    await loadData();
    setRefreshing(false);
  }, [loadData]);

  // Переход на детальный экран
  const navigateToDetails = (id: string) => {
    router.push(`/details/${id}`);
  };

  // Выбор иконки по типу файла
  const getFileIcon = (fileType: string) => {
    switch (fileType) {
      case 'pdf': return 'pdf.fill';
      case 'docx': return 'doc.fill';
      case 'txt': return 'text.fill';
      default: return 'doc.fill';
    }
  };

  // Компонент анимированной карточки результата с иконкой
  const AnimatedResultCard = ({ item, index }: { item: Publication; index: number }) => {
    const scale = useRef(new Animated.Value(0.8)).current;
    const opacity = useRef(new Animated.Value(0)).current;

    useEffect(() => {
      Animated.parallel([
        Animated.spring(scale, {
          toValue: 1,
          friction: 6,
          tension: 40,
          useNativeDriver: true,
        }),
        Animated.timing(opacity, {
          toValue: 1,
          duration: 300,
          delay: index * 30,
          useNativeDriver: true,
        }),
      ]).start();
    }, [index, opacity, scale]);

    return (
      <Animated.View style={{ transform: [{ scale }], opacity }}>
        <TouchableOpacity
          style={[styles.resultCard, { borderColor: colors.border, backgroundColor: colors.cardBackground }]}
          onPress={() => navigateToDetails(item.id)}
          activeOpacity={0.7}>
          <IconSymbol name={getFileIcon(item.fileType)} size={28} color={colors.tint} style={styles.fileIcon} />
          <View style={styles.resultContent}>
            <Text style={[styles.resultTitle, { color: colors.text }]} numberOfLines={2}>
              {item.title}
            </Text>
            <Text style={[styles.resultMeta, { color: colors.icon }]}>
              {item.authors.join(', ')} • {item.year}
            </Text>
          </View>
          <IconSymbol name="chevron.right" size={20} color={colors.icon} />
        </TouchableOpacity>
      </Animated.View>
    );
  };

  // Рендер элемента результата
  const renderResultItem = ({ item, index }: { item: Publication; index: number }) => (
    <AnimatedResultCard item={item} index={index} />
  );

  // Рендер элемента истории
  const renderHistoryItem = ({ item }: { item: string }) => (
    <TouchableOpacity
      style={[styles.historyItem, { borderColor: colors.border }]}
      onPress={() => handleHistoryItemPress(item)}>
      <IconSymbol name="clock" size={18} color={colors.icon} />
      <Text style={[styles.historyText, { color: colors.text }]} numberOfLines={1}>
        {item}
      </Text>
    </TouchableOpacity>
  );

  // Заглушка загрузки
  if (loading) {
    return (
      <View style={[styles.centerContainer, { backgroundColor: colors.background }]}>
        <ActivityIndicator size="large" color={colors.tint} />
        <Text style={[styles.loadingText, { color: colors.icon }]}>Жүктелуде...</Text>
      </View>
    );
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={['top', 'left', 'right']}>
      <View style={[styles.container, { backgroundColor: colors.background }]}>
        {/* Анимированный заголовок */}
        <Animated.View
          style={[
            styles.header,
            {
              opacity: fadeAnim,
              transform: [{ translateY: slideAnim }],
            },
          ]}>
          <Text style={[styles.headerTitle, { color: colors.text }]}>Іздеу</Text>
        </Animated.View>

        {/* Поле поиска */}
        <Animated.View
          style={[
            styles.searchContainer,
            {
              opacity: fadeAnim,
              transform: [{ translateY: slideAnim }],
            },
          ]}>
          <View style={[styles.searchWrapper, { borderColor: colors.border }]}>
            <IconSymbol name="magnifyingglass" size={20} color={colors.icon} />
            <TextInput
              style={[styles.searchInput, { color: colors.text }]}
              placeholder="Жарияланымдарды іздеу..."
              placeholderTextColor={colors.icon}
              value={searchQuery}
              onChangeText={setSearchQuery}
              onSubmitEditing={handleSubmit}
              returnKeyType="search"
            />
            {searchQuery !== '' && (
              <TouchableOpacity onPress={() => setSearchQuery('')}>
                <IconSymbol name="xmark" size={18} color={colors.icon} />
              </TouchableOpacity>
            )}
          </View>
          {searching && (
            <ActivityIndicator size="small" color={colors.tint} style={styles.searchSpinner} />
          )}
        </Animated.View>

        {/* Контент: результаты или история */}
        {searchQuery.trim() !== '' ? (
          // Результаты поиска
          <FlatList
            data={results}
            keyExtractor={(item) => item.id}
            renderItem={renderResultItem}
            contentContainerStyle={styles.resultsList}
            refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.tint} />}
            ListEmptyComponent={
              searching ? null : (
                <View style={styles.emptyContainer}>
                  <IconSymbol name="exclamationmark.triangle.fill" size={50} color={colors.icon} />
                  <Text style={[styles.emptyText, { color: colors.text }]}>Ештеңе табылмады</Text>
                </View>
              )
            }
          />
        ) : (
          // История поиска
          <View style={styles.historyContainer}>
            {searchHistory.length > 0 ? (
              <>
                <View style={styles.historyHeader}>
                  <Text style={[styles.historyTitle, { color: colors.text }]}>Соңғы іздеулер</Text>
                  <TouchableOpacity onPress={clearHistory}>
                    <Text style={[styles.clearHistory, { color: colors.tint }]}>Тазалау</Text>
                  </TouchableOpacity>
                </View>
                <FlatList
                  data={searchHistory}
                  keyExtractor={(item, index) => index.toString()}
                  renderItem={renderHistoryItem}
                  contentContainerStyle={styles.historyList}
                />
              </>
            ) : (
              <View style={styles.emptyContainer}>
                <IconSymbol name="doc.text.fill" size={50} color={colors.icon} />
                <Text style={[styles.emptyText, { color: colors.text }]}>Іздеу тарихы бос</Text>
              </View>
            )}
          </View>
        )}
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
  },
  centerContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
  },
  loadingText: {
    marginTop: 12,
    fontSize: 16,
  },
  header: {
    paddingHorizontal: 20,
    paddingTop: 22,
    paddingBottom: 12,
  },
  headerTitle: {
    fontSize: 28,
    fontWeight: '800',
  },
  searchContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 20,
    marginBottom: 16,
  },
  searchWrapper: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 10,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.04,
    shadowRadius: 18,
    elevation: 3,
  },
  searchInput: {
    flex: 1,
    marginLeft: 10,
    fontSize: 16,
    paddingVertical: 4,
  },
  searchSpinner: {
    marginLeft: 12,
  },
  resultsList: {
    paddingHorizontal: 20,
    paddingBottom: 20,
  },
  resultCard: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    borderWidth: 1,
    borderRadius: 18,
    padding: 18,
    marginBottom: 14,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.04,
    shadowRadius: 16,
    elevation: 2,
  },
  fileIcon: {
    marginRight: 12,
  },
  resultContent: {
    flex: 1,
    marginRight: 12,
  },
  resultTitle: {
    fontSize: 16,
    fontWeight: '700',
    marginBottom: 4,
  },
  resultMeta: {
    fontSize: 14,
    color: '#64748B',
  },
  emptyContainer: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    marginTop: 40,
  },
  emptyText: {
    fontSize: 18,
    marginTop: 16,
    textAlign: 'center',
    lineHeight: 26,
  },
  historyContainer: {
    flex: 1,
    paddingHorizontal: 20,
  },
  historyHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 16,
  },
  historyTitle: {
    fontSize: 18,
    fontWeight: '800',
  },
  clearHistory: {
    fontSize: 16,
    fontWeight: '600',
  },
  historyList: {
    paddingBottom: 20,
  },
  historyItem: {
    flexDirection: 'row',
    alignItems: 'center',
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
    marginBottom: 10,
    borderColor: 'transparent',
    backgroundColor: 'rgba(30, 75, 210, 0.05)',
  },
  historyText: {
    marginLeft: 10,
    fontSize: 16,
    flex: 1,
  },
});