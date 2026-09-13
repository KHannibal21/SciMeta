import { Platform } from 'react-native';

export const Colors = {
  light: {
    // Основные
    text: '#0A1929',           // очень тёмно-синий (почти чёрный) для текста
    background: '#F9FAFB',      // светлый фон с лёгким голубоватым оттенком
    tint: '#1E4BD2',            // глубокий синий для акцентов (кнопки, выделение)
    icon: '#546E7A',            // спокойный серо-синий для иконок

    // Табы
    tabIconDefault: '#9AA9B8',
    tabIconSelected: '#1E4BD2',

    // Границы и карточки
    border: '#E0E7EF',          // светлая граница
    cardBackground: '#FFFFFF',  // белый фон для карточек

    // Статусы
    error: '#D32F2F',           // красный для ошибок и удаления
    success: '#2E7D32',         // зелёный для успешных действий
    warning: '#ED6C02',         // оранжевый для предупреждений
  },
  dark: {
    // Основные
    text: '#F0F4FA',
    background: '#0B1A2A',      // глубокий тёмно-синий фон
    tint: '#5B8CFF',            // яркий, но приятный синий для акцентов
    icon: '#A0B8CC',

    // Табы
    tabIconDefault: '#7089A0',
    tabIconSelected: '#5B8CFF',

    // Границы и карточки
    border: '#253543',
    cardBackground: '#142433',  // чуть светлее фона для карточек

    // Статусы
    error: '#F44336',           // красный
    success: '#4CAF50',         // зелёный
    warning: '#FF9800',         // оранжевый
  },
};

export const Fonts = Platform.select({
  ios: {
    sans: 'system-ui',
    serif: 'ui-serif',
    rounded: 'ui-rounded',
    mono: 'ui-monospace',
  },
  default: {
    sans: 'normal',
    serif: 'serif',
    rounded: 'normal',
    mono: 'monospace',
  },
  web: {
    sans: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
    serif: "Georgia, 'Times New Roman', serif",
    rounded: "'SF Pro Rounded', 'Hiragino Maru Gothic ProN', Meiryo, 'MS PGothic', sans-serif",
    mono: "SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', 'Courier New', monospace",
  },
});