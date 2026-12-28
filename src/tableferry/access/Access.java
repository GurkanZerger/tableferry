// Zerger Database: Access files in and out. read: file -> lines of JSON; write: lines of JSON -> file.
import com.google.gson.*;
import java.io.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import com.healthmarketscience.jackcess.*;
import com.healthmarketscience.jackcess.complex.*;
import com.healthmarketscience.jackcess.query.Query;
import com.healthmarketscience.jackcess.util.*;
public class Access {
  static final Gson G = new GsonBuilder().serializeNulls().disableHtmlEscaping().create();
  static PrintStream out = new PrintStream(new FileOutputStream(FileDescriptor.out), false, StandardCharsets.UTF_8);
  static Map<String, Object> m(Object... kv) { Map<String, Object> r = new LinkedHashMap<>(); for (int i = 0; i < kv.length; i += 2) r.put((String) kv[i], kv[i + 1]); return r; }
  public static void main(String[] a) throws Exception { if (a[0].equals("read")) read(new File(a[1]), false); else if (a[0].equals("code")) read(new File(a[1]), true); else write(new File(a[1]), a[2]); out.flush(); }
  // code: only what a rewrite needs: tables without rows, every saved query, the names of forms, reports and macros, and the streams of the VBA project
  static void read(File f, boolean code) throws Exception {
    try (Database d = new DatabaseBuilder(f).setReadOnly(true).setIgnoreBrokenSystemCatalogIndex(true).open()) {
      d.setDateTimeType(DateTimeType.LOCAL_DATE_TIME); d.setColumnOrder(Table.ColumnOrder.DISPLAY);
      for (String n : d.getTableNames()) {
        Table t; try { t = d.getTable(n); } catch (Exception e) { out.println(G.toJson(m("lost", n, "why", String.valueOf(e.getMessage())))); continue; }
        List<Object> cols = new ArrayList<>(), idx = new ArrayList<>(); List<String> pk = new ArrayList<>();
        for (Column c : t.getColumns()) { boolean need = false; Object def = null; try { need = Boolean.TRUE.equals(c.getProperties().getValue(PropertyMap.REQUIRED_PROP)); def = c.getProperties().getValue(PropertyMap.DEFAULT_VALUE_PROP); } catch (Exception e) {} cols.add(m("name", c.getName(), "type", c.getType().name(), "len", c.getLengthInUnits(), "p", c.getPrecision(), "s", c.getScale(), "auto", c.isAutoNumber(), "need", need, "default", def)); }
        for (Index i : t.getIndexes()) { List<String> k = new ArrayList<>(); for (Index.Column c : i.getColumns()) k.add(c.getName()); if (i.isPrimaryKey()) pk = k; else if (!i.isForeignKey()) idx.add(m("name", i.getName(), "cols", k, "unique", i.isUnique())); }
        out.println(G.toJson(m("table", n, "cols", cols, "pk", pk, "idx", idx, "count", t.getRowCount())));
        if (!code) for (Row r : t) { List<Object> v = new ArrayList<>(); for (Column c : t.getColumns()) v.add(plain(r.get(c.getName()))); out.println(G.toJson(m("r", v))); }
      }
      for (Relationship r : d.getRelationships()) { List<String> x = new ArrayList<>(), y = new ArrayList<>(); for (Column c : r.getFromColumns()) x.add(c.getName()); for (Column c : r.getToColumns()) y.add(c.getName()); out.println(G.toJson(m("fk", r.getToTable().getName(), "cols", y, "to", r.getFromTable().getName(), "tocols", x, "cascade", r.cascadeDeletes()))); }
      try { for (Query q : d.getQueries()) { String s; try { s = q.toSQLString(); } catch (Exception e) { if (code) out.println(G.toJson(m("query", q.getName(), "sql", null, "kind", String.valueOf(q.getType())))); continue; } out.println(G.toJson(m("query", q.getName(), "sql", s))); } } catch (Exception e) { if (code) out.println(G.toJson(m("trouble", "queries", "why", String.valueOf(e.getMessage())))); }
      if (code) { objects(d); vba(d); }
    }
  }
  static void objects(Database d) {
    try { for (Row r : d.getSystemTable("MSysObjects")) { int k = ((Number) r.get("Type")).intValue(); String w = k == -32768 ? "form" : k == -32764 ? "report" : k == -32766 ? "macro" : k == -32761 ? "module" : null; String n = String.valueOf(r.get("Name")); if (w != null && !n.startsWith("~")) out.println(G.toJson(m("object", w, "name", n))); } }
    catch (Exception e) { out.println(G.toJson(m("trouble", "objects", "why", String.valueOf(e.getMessage())))); }
  }
  static void vba(Database d) {
    try {
      Set<String> all = d.getSystemTableNames(); Table t = all.contains("MSysAccessStorage") ? d.getSystemTable("MSysAccessStorage") : null;
      if (t == null) { if (all.contains("MSysAccessObjects")) out.println(G.toJson(m("trouble", "vba", "why", "This file has the Access 2000 format, whose VBA is stored in another way. Save it as .accdb or as Access 2002-2003 and ask again."))); return; }
      Map<Object, Row> at = new HashMap<>(); for (Row r : t) at.put(r.get("Id"), r);
      for (Row r : at.values()) { Row up = at.get(r.get("ParentId")), top = up == null ? null : at.get(up.get("ParentId")); if (up == null || top == null || !(r.get("Lv") instanceof byte[]) || !"VBA".equals(up.get("Name")) || !"VBAProject".equals(top.get("Name"))) continue; out.println(G.toJson(m("stream", r.get("Name"), "b", Base64.getEncoder().encodeToString((byte[]) r.get("Lv"))))); }
    } catch (Exception e) { out.println(G.toJson(m("trouble", "vba", "why", String.valueOf(e.getMessage())))); }
  }
  static Object plain(Object v) throws Exception {
    if (v == null || v instanceof Number || v instanceof Boolean || v instanceof String) return v instanceof Float ? Double.valueOf(v.toString()) : v;
    if (v instanceof LocalDateTime) return v.toString();
    if (v instanceof byte[]) return m("b", Base64.getEncoder().encodeToString((byte[]) v));
    if (v instanceof ComplexValueForeignKey) { List<Object> L = new ArrayList<>(); for (ComplexValue x : ((ComplexValueForeignKey) v).getValues()) L.add(x instanceof Attachment ? ((Attachment) x).getFileName() : x instanceof SingleValue ? String.valueOf(((SingleValue) x).get()) : x instanceof Version ? ((Version) x).getValue() : String.valueOf(x)); return L.isEmpty() ? null : G.toJson(L); }
    return v.toString();
  }
  static void write(File f, String format) throws Exception {
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
    try (Database d = new DatabaseBuilder(f).setFileFormat(format.equals("mdb") ? Database.FileFormat.V2003 : Database.FileFormat.V2010).create()) {
      d.setDateTimeType(DateTimeType.LOCAL_DATE_TIME); Table t = null; List<DataType> kinds = null; List<Object[]> hold = new ArrayList<>(); long n = 0; String line;
      while ((line = in.readLine()) != null) {
        JsonObject o = JsonParser.parseString(line).getAsJsonObject();
        if (o.has("r")) { JsonArray r = o.getAsJsonArray("r"); Object[] v = new Object[r.size()]; for (int i = 0; i < v.length; i++) v[i] = back(r.get(i), kinds.get(i)); hold.add(v); if (hold.size() >= 2000) { t.addRows(hold); n += hold.size(); hold.clear(); } continue; }
        if (t != null && !hold.isEmpty()) { t.addRows(hold); n += hold.size(); hold.clear(); }
        if (o.has("table")) {
          TableBuilder b = new TableBuilder(o.get("table").getAsString()); kinds = new ArrayList<>(); boolean auto = false;
          for (JsonElement e : o.getAsJsonArray("cols")) { JsonObject c = e.getAsJsonObject(); DataType k = DataType.valueOf(c.get("type").getAsString()); ColumnBuilder q = new ColumnBuilder(c.get("name").getAsString(), k); if (k == DataType.TEXT) q.setLengthInUnits(Math.min(255, c.get("len").getAsInt())); if (k == DataType.NUMERIC) { q.setPrecision(Math.min(28, c.get("p").getAsInt())); q.setScale(Math.min(28, c.get("s").getAsInt())); } if (c.get("auto").getAsBoolean() && k == DataType.LONG) { q.setAutoNumber(true); auto = true; } if (c.get("need").getAsBoolean()) q.putProperty(PropertyMap.REQUIRED_PROP, true); b.addColumn(q); kinds.add(k); }
          List<String> pk = list(o.getAsJsonArray("pk")); if (!pk.isEmpty()) b.addIndex(new IndexBuilder(IndexBuilder.PRIMARY_KEY_NAME).addColumns(pk.toArray(new String[0])).setPrimaryKey());
          for (JsonElement e : o.getAsJsonArray("idx")) { JsonObject x = e.getAsJsonObject(); IndexBuilder q = new IndexBuilder(x.get("name").getAsString()).addColumns(list(x.getAsJsonArray("cols")).toArray(new String[0])); if (x.get("unique").getAsBoolean()) q.setUnique(); try { b.addIndex(q); } catch (Exception z) {} }
          t = b.toTable(d); if (auto) t.setAllowAutoNumberInsert(true);
        } else if (o.has("fk")) {
          try { RelationshipBuilder q = new RelationshipBuilder(d.getTable(o.get("to").getAsString()), d.getTable(o.get("fk").getAsString())); List<String> x = list(o.getAsJsonArray("tocols")), y = list(o.getAsJsonArray("cols")); for (int i = 0; i < x.size(); i++) q.addColumns(x.get(i), y.get(i)); q.setReferentialIntegrity(); if (o.get("cascade").getAsBoolean()) q.setCascadeDeletes(); q.toRelationship(d); } catch (Exception e) { out.println(G.toJson(m("lost", "relation " + o.get("fk").getAsString(), "why", String.valueOf(e.getMessage())))); }
        }
      }
      if (t != null && !hold.isEmpty()) { t.addRows(hold); n += hold.size(); }
      out.println(G.toJson(m("rows", n)));
    }
  }
  static List<String> list(JsonArray a) { List<String> r = new ArrayList<>(); for (JsonElement e : a) r.add(e.getAsString()); return r; }
  static Object back(JsonElement e, DataType k) {
    if (e.isJsonNull()) return k == DataType.BOOLEAN ? Boolean.FALSE : null;
    if (e.isJsonObject()) return Base64.getDecoder().decode(e.getAsJsonObject().get("b").getAsString());
    switch (k) { case BOOLEAN: return e.getAsJsonPrimitive().isBoolean() ? e.getAsBoolean() : e.getAsDouble() != 0; case LONG: return e.getAsInt(); case INT: return e.getAsShort(); case BIG_INT: return e.getAsLong(); case DOUBLE: return e.getAsDouble(); case MONEY: case NUMERIC: return new BigDecimal(e.getAsString()); case SHORT_DATE_TIME: return LocalDateTime.parse(e.getAsString()); default: return e.getAsString(); }
  }
}
