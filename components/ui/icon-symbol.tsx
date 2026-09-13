import MaterialIcons from "@expo/vector-icons/MaterialIcons";
import { SymbolWeight } from "expo-symbols";
import { OpaqueColorValue, StyleProp, TextStyle } from "react-native";

// ============================================================================
// МАППИНГ SF Symbols → Material Icons
// ============================================================================
const MAPPING = {
  // ==========================================================================
  // ТАБЫ / НАВИГАЦИЯ
  // ==========================================================================
  "house.fill": "home",
  "doc.fill": "description",
  "books.vertical.fill": "library-books",
  magnifyingglass: "search",

  // ==========================================================================
  // ДЕЙСТВИЯ
  // ==========================================================================
  "arrow.up.doc.fill": "file-upload",
  "arrow.down.doc.fill": "file-download",
  pencil: "edit",
  "trash.fill": "delete",
  "square.and.arrow.up": "share",
  checkmark: "check",
  xmark: "close",
  ellipsis: "more-horiz",

  // ==========================================================================
  // НАВИГАЦИЯ (стрелки)
  // ==========================================================================
  "chevron.left": "chevron-left",
  "chevron.right": "chevron-right",
  "chevron.down": "expand-more",
  "chevron.up": "expand-less",
  "arrow.uturn.backward": "undo",

  // ==========================================================================
  // СТАТУСЫ / УВЕДОМЛЕНИЯ
  // ==========================================================================
  "checkmark.circle.fill": "check-circle",
  "xmark.circle.fill": "cancel",
  "exclamationmark.triangle.fill": "warning",
  "exclamationmark.triangle": "warning-amber",
  "info.circle.fill": "info",
  "questionmark.circle.fill": "help",

  // ==========================================================================
  // НАУЧНЫЕ / МЕТАДАННЫЕ
  // ==========================================================================
  "person.fill": "person",
  "person.text.rectangle": "badge",
  "person.slash": "person-off",
  calendar: "calendar-today",
  "tag.fill": "local-offer",
  link: "link",
  "doc.text.fill": "article",
  "text.quote": "format-quote",
  "quote.opening": "format-quote",
  globe: "public",
  "book.fill": "book",
  "note.text": "sticky-note-2",

  // ==========================================================================
  // ТИПЫ ДОКУМЕНТОВ
  // ==========================================================================
  "pdf.fill": "picture-as-pdf",
  "doc.richtext.fill": "article",
  "text.fill": "text-snippet",
  "text.alignleft": "short-text",
  "doc.on.doc": "content-copy",
  "doc.text.magnifyingglass": "find-in-page",
  clock: "schedule",

  // ==========================================================================
  // 🧠 ML / AI / МАГИЯ
  // ==========================================================================
  "wand.and.stars": "auto-fix-high",
  sparkles: "auto-awesome",
  "brain.head.profile": "psychology",
  "chart.bar.fill": "bar-chart",
  "cpu.fill": "memory",
  function: "functions",
  "waveform.path": "show-chart",

  // ==========================================================================
  // 🌐 СЕРВЕР / ОБЛАКО / СЕТЬ
  // ==========================================================================
  "server.rack": "dns",
  "cloud.fill": "cloud",
  "cloud.upload.fill": "cloud-upload",
  "cloud.download.fill": "cloud-download",
  "icloud.fill": "cloud",
  "network": "network-check",
  "database.fill": "storage",

  // ==========================================================================
  // ИЗБРАННОЕ / РЕЙТИНГИ
  // ==========================================================================
  star: "star-border",
  "star.fill": "star",
  "star.leadinghalf.filled": "star-half",

  // ==========================================================================
  // ДОПОЛНИТЕЛЬНЫЕ (могут пригодиться)
  // ==========================================================================
  "square.grid.2x2": "grid-view",
  "list.bullet": "view-list",
  "slider.horizontal.3": "tune",
  plus: "add",
  minus: "remove",
  "gearshape.fill": "settings",
  "bell.fill": "notifications",
  "envelope.fill": "email",
  "paperplane.fill": "send",
  "tray.full": "inbox",
  "folder.fill": "folder",
  "lock.fill": "lock",
  "eye.fill": "visibility",
  "eye.slash.fill": "visibility-off",

  // ==========================================================================
  // ДОПОЛНИТЕЛЬНО ДЛЯ ЭКСПОРТА / СИНХРОНИЗАЦИИ
  // ==========================================================================
  "arrow.triangle.2.circlepath": "sync",
  "arrow.clockwise": "refresh",
  "square.and.arrow.down": "download",
  "square.and.pencil": "edit-note",
  "text.badge.checkmark": "fact-check",
  "text.magnifyingglass": "manage-search",

  // ==========================================================================
  // 🆕 ДОБАВЛЕНО ДЛЯ ANALYTICS SCREEN
  // ==========================================================================
  "internaldrive.fill": "sd-storage",
  tray: "inventory-2",
  "clock.fill": "schedule",
  "arrow.down.circle.fill": "arrow-circle-down",
  // ==========================================================================
  // 🆕 ДОБАВЛЕНО ДЛЯ LIBRARY SCREEN
  // ==========================================================================
  "arrow.up.arrow.down": "swap-vert",           // Sort modal - иконка сортировки
  "hand.point.up.left.fill": "pan-tool",        // Swipe hint - рука
  "arrow.up": "arrow-upward",                   // Sort order - вверх
  "arrow.down": "arrow-downward",               // Sort order - вниз
  "arrow.left": "arrow-back",        
  "arrow.right": "arrow-forward",
  textformat: "text-format",                    // Sort by title
} as const;

export type IconSymbolName = keyof typeof MAPPING;

// ============================================================================
// КОМПОНЕНТ
// ============================================================================
export function IconSymbol({
  name,
  size = 24,
  color,
  style,
  weight: _weight,
}: {
  name: IconSymbolName;
  size?: number;
  color: string | OpaqueColorValue;
  style?: StyleProp<TextStyle>;
  weight?: SymbolWeight;
}) {
  const iconName = MAPPING[name];

  // Fallback на случай если иконка не найдена
  if (!iconName) {
    console.warn(`⚠️ [IconSymbol] Unknown icon name: ${name}`);
    return (
      <MaterialIcons
        color={color}
        size={size}
        name="help-outline"
        style={style}
      />
    );
  }

  return (
    <MaterialIcons
      color={color}
      size={size}
      name={iconName as any}
      style={style}
    />
  );
}