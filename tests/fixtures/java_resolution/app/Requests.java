package app;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;
import helpers.SqlHelpers;

public final class Requests {
    public static String start(String account) {
        return SqlHelpers.sanitizeForSql(account);
    }

    public static PreparedStatement bind(Connection conn, String account) throws SQLException {
        return SqlHelpers.parameterizedLookup(conn, account);
    }

    public static String ambiguous() {
        return SqlHelpers.choose(null);
    }

    public static String exact() {
        return SqlHelpers.choose("account");
    }

    public static String nested(String account) {
        return helpers.SqlHelpers.forward(account);
    }

    public static String missing(String account) {
        return External.clean(account);
    }

    public static String recursive(String account) {
        return SqlHelpers.repeat(account);
    }

    public static String instance(SqlHelpers helper, String account) {
        return helper.passThrough(account);
    }

    public static String twoOnOneLine(String account) {
        return SqlHelpers.choose("x") + SqlHelpers.sanitizeForSql(account);
    }
}
