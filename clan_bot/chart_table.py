"""
Спільні параметри matplotlib-таблиць для читабельності в прев'ю Telegram
(ширше зображення, більший шрифт, вищий DPI; довгі списки — посторінково).
"""

from .plotting import plt  # matplotlib лише для тих, хто малює
CHART_TABLE_DPI = 200
CHART_TABLE_WIDTH_IN = 22.0
CHART_TABLE_MAX_ROWS_PER_PAGE = 60
# Telegram відхиляє фото як PHOTO_INVALID_DIMENSIONS, якщо (ширина+висота) у пікселях
# перевищує ~10000. Тримаємо запас нижче цього ліміту.
TELEGRAM_PHOTO_MAX_DIM_SUM = 9200
CHART_TABLE_BG = "#1a1a1e"
CHART_TABLE_EDGE = "#3f3f46"
CHART_TABLE_HEADER_BG = "#27272a"
CHART_TABLE_ROW_A = "#18181b"
CHART_TABLE_ROW_B = "#1f1f23"
CHART_TABLE_TEXT = "#d4d4d8"
CHART_TABLE_HEADER_TEXT = "#e4e4e7"


def chart_table_layout(data_rows: int) -> dict:
    """figsize, dpi, шрифти — залежно від кількості рядків даних (без заголовка таблиці)."""
    n = max(1, int(data_rows))
    fig_h = min(34.0, max(7.0, n * 0.58 + 2.8))
    if n <= 12:
        cell_fs, hdr_fs, title_fs, scale_y = 20, 21, 24, 2.7
    elif n <= 25:
        cell_fs, hdr_fs, title_fs, scale_y = 18, 19, 22, 2.5
    elif n <= 40:
        cell_fs, hdr_fs, title_fs, scale_y = 16, 17, 20, 2.3
    else:
        cell_fs, hdr_fs, title_fs, scale_y = 15, 16, 19, 2.15

    # Місце під заголовок має бути фіксованим у ДЮЙМАХ, а не часткою висоти —
    # інакше при великій к-сті рядків (великий fig_h) той самий % перетворюється
    # на величезний порожній розрив над таблицею (бо fig.patch/ax той самий колір,
    # і bbox_inches='tight' не обрізає "порожнечу" — вона фарбована).
    title_inches = 0.95  # запас під 1-3-рядковий заголовок
    bottom_margin = 0.02
    top_margin_frac = min(0.30, title_inches / fig_h)
    table_bbox = (0.02, bottom_margin, 0.96, max(0.5, 1.0 - bottom_margin - top_margin_frac))

    # Запобіжник PHOTO_INVALID_DIMENSIONS: DPI впливає лише на чіткість/розмір у пікселях,
    # НЕ на відносний розмір тексту в картинці (шрифт у пунктах прив'язаний до дюймів,
    # а не до DPI) — тож зменшення DPI тут ніяк не робить текст візуально дрібнішим
    # у стисненому прев'ю Telegram, лише прибирає зайву "сирову" роздільність.
    dpi = CHART_TABLE_DPI
    est_dim_sum = (CHART_TABLE_WIDTH_IN + fig_h) * dpi
    if est_dim_sum > TELEGRAM_PHOTO_MAX_DIM_SUM:
        dpi = max(72, int(dpi * TELEGRAM_PHOTO_MAX_DIM_SUM / est_dim_sum))

    return {
        "figsize": (CHART_TABLE_WIDTH_IN, fig_h),
        "dpi": dpi,
        "cell_fontsize": cell_fs,
        "header_fontsize": hdr_fs,
        "title_fontsize": title_fs,
        "scale_y": scale_y,
        "table_bbox": table_bbox,
    }


RATING_2COL_WIDTH_IN = 30.0


def chart_table_layout_2col(rows_per_col: int) -> dict:
    """
    Макет для ДВОХ таблиць поруч в одній картинці (замість однієї вузької й дуже
    високої) — ширина замінює висоту, тому в стисненому прев'ю Telegram текст
    виглядає значно більшим при тій самій к-сті рядків.
    """
    n = max(1, int(rows_per_col))
    fig_h = min(24.0, max(6.0, n * 0.62 + 2.8))
    if n <= 13:
        cell_fs, hdr_fs, title_fs, scale_y = 19, 20, 23, 2.5
    elif n <= 20:
        cell_fs, hdr_fs, title_fs, scale_y = 17, 18, 21, 2.3
    else:
        cell_fs, hdr_fs, title_fs, scale_y = 16, 17, 20, 2.15

    title_inches = 0.95
    bottom_margin = 0.02
    top_margin_frac = min(0.30, title_inches / fig_h)
    col_height = max(0.5, 1.0 - bottom_margin - top_margin_frac)

    dpi = CHART_TABLE_DPI
    est_dim_sum = (RATING_2COL_WIDTH_IN + fig_h) * dpi
    if est_dim_sum > TELEGRAM_PHOTO_MAX_DIM_SUM:
        dpi = max(72, int(dpi * TELEGRAM_PHOTO_MAX_DIM_SUM / est_dim_sum))

    return {
        "figsize": (RATING_2COL_WIDTH_IN, fig_h),
        "dpi": dpi,
        "cell_fontsize": cell_fs,
        "header_fontsize": hdr_fs,
        "title_fontsize": title_fs,
        "scale_y": scale_y,
        "col_bbox_left": (0.015, bottom_margin, 0.465, col_height),
        "col_bbox_right": (0.520, bottom_margin, 0.465, col_height),
    }


def paginate_rows(rows, max_per_page=None):
    """Розбити список рядків на сторінки."""
    cap = max_per_page or CHART_TABLE_MAX_ROWS_PER_PAGE
    if not rows:
        return [[]]
    if len(rows) <= cap:
        return [rows]
    return [rows[i : i + cap] for i in range(0, len(rows), cap)]


def style_matplotlib_table(table, layout):
    """Темна тема + шрифти для plt.table."""
    for (row, col), cell in table.get_celld().items():
        cell.set_edgecolor(CHART_TABLE_EDGE)
        txt = cell.get_text()
        if hasattr(txt, "set_interpretation"):
            txt.set_interpretation("none")
        if row == 0:
            cell.set_text_props(
                weight="bold",
                color=CHART_TABLE_HEADER_TEXT,
                fontsize=layout["header_fontsize"],
            )
            cell.set_facecolor(CHART_TABLE_HEADER_BG)
        else:
            cell.set_text_props(
                color=CHART_TABLE_TEXT,
                fontsize=layout["cell_fontsize"],
            )
            cell.set_facecolor(
                CHART_TABLE_ROW_A if row % 2 == 0 else CHART_TABLE_ROW_B
            )
