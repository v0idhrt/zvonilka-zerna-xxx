// Adapted from the shadcn dashboard-01 data table
import { Fragment, type ReactNode, useId, useRef, useEffect, useState } from "react";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  getPaginationRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  ArrowDown, ArrowUp, Columns3,
  Download,
  ChevronRight,
  ChevronLeft,
  Search, SlidersHorizontal, X,
} from "@/components/ui/icons";
import { B, Empty, Input } from "./common";
import { fmtIfIsoDate, type Row } from "@/entities/model";
import Papa from "papaparse";
export type Cols = Record<
  string,
  string | [(r: Row) => ReactNode, ((r: Row) => string | number)?]
>;
export function Grid({
  rows,
  cols,
  onRowClick, actionColumn,
  selection, bulk,
  compact = false,
  tools,
  actions, onExportJson,
  filterCount, resetFilters, emptyHint, hidden=[], summary, groupBy,
}: {
  rows: Row[];
  cols: Cols;
  onRowClick?: (row: Row) => void;
  actionColumn?: string;
  selection?:{ids:string[],on:(ids:string[])=>void};
  bulk?: (sel: Row[]) => ReactNode;
  compact?: boolean;
  tools?: ReactNode;
  actions?: ReactNode;
  onExportJson?: (rows: Row[]) => void;
  groupBy?: string;
  hidden?: string[]; summary?: (rows:Row[])=>ReactNode;
  resetFilters?:()=>void; emptyHint?:ReactNode;
  filterCount?: number;
}) {
  const filterId = useId();
  const [filtersOpen, setFiltersOpen] = useState(false);
  const columnsButton = useRef<HTMLButtonElement>(null);
  const [settings, show] = useState(false);
  const mobile = useIsMobile();
  const [full, setFull] = useState(false);
  const [expanded, setExpanded] = useState<string>();
  // Keep the cell element mounted across live updates and dialog state changes.
  function renderCell(id:string, row:Row){
    const column=cols[id]
    if(typeof column==='string'){
      const raw=row[column]
      return raw?fmtIfIsoDate(raw):'—'
    }
    const rendered=column[0](row)
    return typeof rendered==='string'?fmtIfIsoDate(rendered):rendered
  }
  const columns: ColumnDef<Row>[] = Object.entries(cols).map(([title, x]) => ({
    id: title,
    header: title,
    accessorFn: (r) => (typeof x === "string" ? r[x] : (x[1]?.(r) ?? "")),
    enableSorting: typeof x === "string" || !!x[1],
  }));
  const selectedIds=Object.fromEntries((selection?.ids||[]).map(id=>[id,true]))
  const table = useReactTable({
    ...(selection?{
      state:{rowSelection:selectedIds},
      onRowSelectionChange:(update:import('@tanstack/react-table').Updater<Record<string,boolean>>)=>{
        const next=typeof update==='function'?update(selectedIds):update
        selection.on(Object.keys(next).filter(k=>next[k]))
      }
    }:{}),
    data: rows,
    columns,
    getRowId: (r) => r.id,
    autoResetPageIndex: false,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: {
      columnVisibility:Object.fromEntries(hidden.map(k=>[k,false])),
      pagination: { pageSize: compact ? 100 : 12, pageIndex: 0 },
    },
  });
  const pages = table.getPageCount(),
    page = table.getState().pagination.pageIndex;
  const folded =
    mobile && !settings && !compact && !full && table.getVisibleLeafColumns().length > 2;
  useEffect(() => {
    if (page > 0 && page >= pages) table.firstPage();
  }, [pages, page, table]);
  const sel = table.getFilteredSelectedRowModel().rows.map((r) => r.original);
  const visibleRows = () => table.getSortedRowModel().rows.map(r => r.original);
  function download() {
    const csv = Papa.unparse(
      table.getSortedRowModel().rows.map((r) =>
        Object.fromEntries(
          r
            .getVisibleCells()
            .filter((c) => c.column.getCanSort())
            .map((c) => {
              const val = c.getValue();
              return [c.column.id, typeof val === "string" ? fmtIfIsoDate(val) : val];
            }),
        ),
      ),
      { escapeFormulae: true, delimiter: ";" },
    );
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\ufeff", csv]));
    a.download = "Voice.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  }
  return (
    <div className="stack min-w-0 data-grid" onKeyDown={e => {
      if (settings && e.key === "Escape") {
        e.stopPropagation();
        show(false);
        columnsButton.current?.focus();
      }
    }}>
      {!compact && (
        <div className="grid-tools">
          <div className="find">
            <Search />
            <Input
              type="search"
              name="table-filter-query"
              autoComplete="off"
              spellCheck={false}
              data-lpignore="true"
              data-1p-ignore="true"
              data-bwignore="true"
              aria-label="Поиск по таблице"
              value={table.getState().globalFilter??""}
              placeholder={mobile ? "Поиск" : "Поиск по таблице"}
              onChange={(e) => {
                table.setGlobalFilter(e.target.value);
                table.firstPage();
              }}
            />
          </div>
          {tools && (
            <B variant="outline" className="filter-toggle" aria-label="Фильтры" title="Фильтры"
              aria-expanded={filtersOpen} aria-controls={filterId} onClick={() => setFiltersOpen(!filtersOpen)}>
              <SlidersHorizontal/><span>Фильтры</span>
              {!!filterCount && <small>{filterCount}</small>}
            </B>
          )}
          {!onExportJson&&<span className="table-count">Всего {table.getFilteredRowModel().rows.length}</span>}
          <div className="grid-commands">
            <B variant="outline" size="icon" aria-label="Колонки" title="Колонки" ref={columnsButton} aria-pressed={settings} onClick={() => show(!settings)}>
              <Columns3 />
            </B>
            <B variant="outline" className="export-button" aria-label="Экспорт CSV" title={onExportJson?"CSV строки таблицы, видимые колонки":"Экспорт CSV"} onClick={download}>
              <Download /><span>Экспорт </span>CSV{onExportJson&&<small className="export-unit"> строки</small>}
            </B>
            {onExportJson && (
              <B variant="outline" className="export-button" aria-label="Экспорт JSON" title="JSON результаты с позициями"
                disabled={!table.getFilteredRowModel().rows.length} onClick={() => onExportJson(visibleRows())}>
                <Download /><span>Экспорт </span>JSON<small className="export-unit"> результаты</small>
              </B>
            )}
            {actions}
          </div>
        </div>
      )}
      {!compact && tools && (
        <div id={filterId} className={filtersOpen ? "filter-fields" : undefined} hidden={!filtersOpen && !filterCount}>
          {filtersOpen && tools}
          {!!filterCount && resetFilters && (
            <B variant="ghost" size="sm" onClick={()=>{resetFilters();table.firstPage()}}>
              <X/>Сбросить фильтры
            </B>
          )}
        </div>
      )}
      {!compact && sel.length > 0 && bulk?.(sel)}
      {settings && mobile && (
        <label className="column-choice">
          <input type="checkbox" checked={full} onChange={e => setFull(e.target.checked)} />
          Полная таблица
        </label>
      )}
      {summary?.(visibleRows())}
      <div className="gridbox">
        <Table className={folded ? "folded" : undefined}>
          <TableHeader>
            {table.getHeaderGroups().map((h) => (
              <TableRow key={h.id}>
                {(bulk||selection) && (
                  <TableHead className="check-cell">
                    <input
                      aria-label="Выбрать страницу" ref={el=>{if(el)el.indeterminate=table.getIsSomePageRowsSelected()}}
                      type="checkbox"
                      checked={table.getIsAllPageRowsSelected()}
                      onChange={table.getToggleAllPageRowsSelectedHandler()}
                    />
                  </TableHead>
                )}
                {settings ? table.getAllLeafColumns().map(column => (
                  <TableHead key={column.id}>
                    <label className="column-choice">
                      <span>{column.id}</span>
                      <input type="checkbox" checked={column.getIsVisible()}
                        disabled={column.getIsVisible() && table.getVisibleLeafColumns().length === 1}
                        onChange={column.getToggleVisibilityHandler()} />
                    </label>
                  </TableHead>
                )) : h.headers.slice(0, folded ? 2 : undefined).map((c) => (
                  <TableHead
                    key={c.id}
                    title={c.column.getCanSort() ? "Сортировать" : undefined}
                    aria-sort={c.column.getIsSorted()==='asc'?'ascending':c.column.getIsSorted()==='desc'?'descending':undefined}
                    tabIndex={c.column.getCanSort()?0:undefined}
                    onKeyDown={event=>{
                      if(c.column.getCanSort()&&['Enter',' '].includes(event.key)){
                        event.preventDefault()
                        c.column.getToggleSortingHandler()?.(event)
                      }
                    }}
                    onClick={c.column.getToggleSortingHandler()}
                  >
                    {compact ? c.id : (
                      <span className="th-head">
                        <span>{c.column.id === actionColumn ? <span className="sr-only">{c.id}</span> : c.id}</span>
                        <span className="th-slot" aria-hidden="true">
                          {c.column.getCanSort() &&
                            (c.column.getIsSorted()
                              ? c.column.getIsSorted() === "asc"
                                ? <ArrowUp size={14}/>
                                : <ArrowDown size={14}/>
                              : null)}
                        </span>
                      </span>
                    )}
                  </TableHead>
                ))}
                {folded && (
                  <TableHead className="check-cell">
                    <span className="sr-only">Подробности</span>
                  </TableHead>
                )}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {table.getRowModel().rows.map((r,index,pageRows) => (
              <Fragment key={r.id}>
                <TableRow data-continuation={groupBy&&index>0&&r.original[groupBy]===pageRows[index-1].original[groupBy]?"true":undefined}>
                  {(bulk||selection) && (
                    <TableCell>
                      <input
                        aria-label="Выбрать строку"
                        type="checkbox"
                        checked={r.getIsSelected()}
                        onChange={r.getToggleSelectedHandler()}
                      />
                    </TableCell>
                  )}
                  {(settings ? r.getAllCells() : r.getVisibleCells())
                    .slice(0, folded ? 2 : undefined)
                    .map((c) => (
                      <TableCell key={c.id}
                        data-muted={settings && !c.column.getIsVisible() || undefined}
                        className={onRowClick && c.column.id !== actionColumn ? "cursor-pointer" : undefined}
                        onClick={onRowClick && c.column.id !== actionColumn ? event => {
                          const target = event.target;
                          if (!(target instanceof Element) || !event.currentTarget.contains(target)) return;
                          if (target.closest("a,button,input,label,select,textarea,[role=button]")) return;
                          if (window.getSelection()?.type === "Range") return;
                          onRowClick(r.original);
                        } : undefined}
                      >
                        {renderCell(c.column.id,r.original)}
                      </TableCell>
                    ))}
                  {folded && (
                    <TableCell>
                      <B
                        size="icon"
                        variant="ghost"
                        aria-label="Подробности"
                        aria-expanded={expanded === r.id}
                        onClick={() =>
                          setExpanded(expanded === r.id ? undefined : r.id)
                        }
                      >
                        <ChevronRight
                          className={expanded === r.id ? "rotate-90" : ""}
                        />
                      </B>
                    </TableCell>
                  )}
                </TableRow>
                {folded && expanded === r.id && (
                  <TableRow>
                    <TableCell colSpan={bulk||selection ? 4 : 3}>
                      <dl className="row-fields">
                        {r
                          .getVisibleCells()
                          .slice(2)
                          .map((c) => (
                            <div key={c.id}>
                              <dt>{c.column.id}</dt>
                              <dd>
                                {renderCell(c.column.id,r.original)}
                              </dd>
                            </div>
                          ))}
                      </dl>
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </div>
      {!table.getRowModel().rows.length && (table.getState().globalFilter?<article><p>По запросу ничего не найдено</p><B variant="outline" onClick={()=>table.setGlobalFilter("")}>Очистить поиск</B></article>:filterCount&&resetFilters?<article role="status"><p>По выбранным фильтрам нет записей</p></article>:emptyHint?<article role="status">{emptyHint}</article>:<Empty />)}
      {(!compact || table.getPageCount() > 1) && (
        <div className="line">
          <p>{onExportJson?"Строк":"Всего"} {table.getFilteredRowModel().rows.length}</p>
          <div className="row">
            <B
              size="sm"
              variant="outline"
              aria-label="Предыдущая страница"
              disabled={!table.getCanPreviousPage()}
              onClick={() => table.previousPage()}
            >
              <ChevronLeft />
            </B>
            {pages ? page + 1 : 0} / {table.getPageCount() || 1}
            <B
              size="sm"
              variant="outline"
              aria-label="Следующая страница"
              disabled={!table.getCanNextPage()}
              onClick={() => table.nextPage()}
            >
              <ChevronRight />
            </B>
          </div>
        </div>
      )}
    </div>
  );
}
