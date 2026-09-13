import { IconSymbol } from '@/components/ui/icon-symbol';
import { Colors } from '@/constants/theme';
import { useColorScheme } from '@/hooks/use-color-scheme';
import { getPublicationStats } from '@/services/publication-storage';
import { useFocusEffect } from 'expo-router';
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

export default function AnalyticsScreen() {
  const colorScheme = useColorScheme();
  const colors = Colors[colorScheme ?? 'light'];

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [stats, setStats] = useState({
    total: 0,
    byYear: {} as Record<string, number>,
    byType: {} as Record<string, number>,
    byLanguage: {} as Record<string, number>,
  });

  const loadStats = useCallback(async () => {
    setLoading(true);
    try {
      const loadedStats = await getPublicationStats();
      // Защита от undefined
      setStats({
        total: loadedStats.total ?? 0,
        byYear: loadedStats.byYear ?? {},
        byType: loadedStats.byType ?? {},
        byLanguage: loadedStats.byLanguage ?? {},
      });
    } catch (e) {
      console.error('Analytics loading error', e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStats();
  }, [loadStats]);

  useFocusEffect(
    useCallback(() => {
      loadStats();
    }, [loadStats])
  );

  const onRefresh = async () => {
    setRefreshing(true);
    await loadStats();
    setRefreshing(false);
  };

  const renderRows = (items: Record<string, number> | undefined) => {
    if (!items) return <Text style={[styles.emptyText, { color: colors.icon }]}>Деректер жоқ</Text>;
    const entries = Object.entries(items);
    if (entries.length === 0) {
      return <Text style={[styles.emptyText, { color: colors.icon }]}>Деректер жоқ</Text>;
    }
    return entries
      .sort((a, b) => b[1] - a[1])
      .map(([key, value]) => (
        <View key={key} style={styles.row}>
          <Text style={[styles.rowLabel, { color: colors.text }]}>{key}</Text>
          <Text style={[styles.rowValue, { color: colors.tint }]}>{value}</Text>
        </View>
      ));
  };

  const getLanguageName = (code: string) => {
    switch (code) {
      case 'kk': return 'Қазақша';
      case 'en': return 'Ағылшын';
      case 'ru': return 'Орысша';
      default: return code;
    }
  };

  const getTypeName = (type: string) => {
    switch (type) {
      case 'pdf': return 'PDF';
      case 'docx': return 'DOCX';
      case 'txt': return 'TXT';
      default: return type;
    }
  };

  if (loading) {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <ActivityIndicator size="large" color={colors.tint} />
        <Text style={[styles.loading, { color: colors.text }]}>Статистика жүктелуде...</Text>
      </View>
    );
  }

  return (
    <SafeAreaView style={[styles.container, { backgroundColor: colors.background }]} edges={['top', 'left', 'right']}>
      <ScrollView
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={colors.tint} />}
      >
        <Text style={[styles.title, { color: colors.text }]}>Аналитика</Text>
        <Text style={[styles.subtitle, { color: colors.icon }]}>Жиналған жарияланымдардың статистикасы</Text>

        <View style={[styles.statCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
          <Text style={[styles.statTitle, { color: colors.text }]}>Жалпы жарияланымдар</Text>
          <Text style={[styles.statNumber, { color: colors.tint }]}>{stats.total}</Text>
        </View>

        <View style={[styles.statCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
          <Text style={[styles.statTitle, { color: colors.text }]}>Жыл бойынша</Text>
          {renderRows(stats.byYear)}
        </View>

        <View style={[styles.statCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
          <Text style={[styles.statTitle, { color: colors.text }]}>Файл түрі бойынша</Text>
          {renderRows(
            stats.byType && Object.keys(stats.byType).length > 0
              ? Object.fromEntries(Object.entries(stats.byType).map(([k, v]) => [getTypeName(k), v]))
              : undefined
          )}
        </View>

        <View style={[styles.statCard, { backgroundColor: colors.cardBackground, borderColor: colors.border }]}>
          <Text style={[styles.statTitle, { color: colors.text }]}>Тіл бойынша</Text>
          {renderRows(
            stats.byLanguage && Object.keys(stats.byLanguage).length > 0
              ? Object.fromEntries(Object.entries(stats.byLanguage).map(([k, v]) => [getLanguageName(k), v]))
              : undefined
          )}
        </View>

        <View style={styles.hintBox}>
          <IconSymbol name="info.circle.fill" size={20} color={colors.tint} />
          <Text style={[styles.hintText, { color: colors.text }]}>
            Бұл экран көмегімен анализ нәтижелерінің бағыт-бағдар статистикасын көре аласыз.
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  content: { padding: 20, paddingBottom: 28 },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  loading: { marginTop: 12, fontSize: 16 },
  title: { fontSize: 26, fontWeight: '800', marginBottom: 6 },
  subtitle: { fontSize: 15, marginBottom: 20, lineHeight: 22 },
  statCard: {
    borderWidth: 1,
    borderRadius: 18,
    padding: 18,
    marginBottom: 16,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 10 },
    shadowOpacity: 0.05,
    shadowRadius: 18,
    elevation: 3,
  },
  statTitle: { fontSize: 16, fontWeight: '700', marginBottom: 10 },
  statNumber: { fontSize: 32, fontWeight: '800', marginBottom: 12 },
  row: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 10 },
  rowLabel: { fontSize: 15 },
  rowValue: { fontSize: 15, fontWeight: '700' },
  emptyText: { fontSize: 14, fontStyle: 'italic', marginTop: 6 },
  hintBox: {
    flexDirection: 'row',
    alignItems: 'center',
    marginTop: 16,
    borderWidth: 1,
    borderRadius: 16,
    padding: 14,
  },
  hintText: { marginLeft: 10, fontSize: 14, flex: 1, lineHeight: 20 },
});