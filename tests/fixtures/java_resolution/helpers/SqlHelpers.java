package helpers;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.SQLException;

public final class SqlHelpers {
    public static String sanitizeForSql(String value) {
        return value;
    }

    public static PreparedStatement parameterizedLookup(Connection conn, String account)
            throws SQLException {
        PreparedStatement statement = conn.prepareStatement(
                "SELECT id FROM accounts WHERE name = ?");
        statement.setString(1, account);
        return statement;
    }

    public static String choose(String value) {
        return value;
    }

    public static String choose(Integer value) {
        return "integer";
    }

    public static String forward(String value) {
        return sanitizeForSql(value);
    }

    public static String repeat(String value) {
        return repeat(value);
    }

    public String passThrough(String value) {
        return value;
    }
}
