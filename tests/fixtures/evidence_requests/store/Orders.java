package store;

import java.sql.SQLException;
import java.sql.Statement;
import support.Audit;
import support.Formatter;
import support.Keys;

final class Orders {
    void a(Statement statement, String first, String second) throws SQLException {
        String part = Keys.side(first) + Keys.escaped(second);
        statement.executeQuery("SELECT id FROM orders WHERE code = " + part);
    }

    void b(Statement statement, String input) throws SQLException {
        statement.executeQuery("SELECT id FROM orders WHERE side = " + Keys.unsafeRaw(input));
    }

    void c(Statement statement, String input) throws SQLException {
        String part = Keys.escaped(input);
        String table = "orders";
        String column = "code";
        int limit = 10;
        Audit.note("lookup");
        statement.executeQuery("SELECT id FROM " + table + " WHERE " + column + " = " + part);
    }

    void d(Statement statement, String input) throws SQLException {
        String part = direction(input);
        statement.executeQuery("SELECT id FROM orders ORDER BY id " + part);
    }

    void e(Statement statement, String input) throws SQLException {
        Audit.note(input);
        String part = Keys.escaped(input);
        statement.executeQuery("SELECT id FROM orders WHERE code = " + part);
    }

    void f(Statement statement, Formatter formatter, String input) throws SQLException {
        String part = formatter.format(input);
        statement.executeQuery("SELECT id FROM orders WHERE code = " + part);
    }

    void g(Statement statement, String input) throws SQLException {
        String part = Keys.number(input);
        statement.executeQuery("SELECT id FROM orders WHERE id = " + part);
    }

    void h(Statement statement) throws SQLException {
        Audit.note("totals");
        statement.executeQuery("SELECT id " + "FROM orders");
    }

    private static String direction(String value) {
        return "ASC".equals(value) ? "ASC" : "DESC";
    }
}
