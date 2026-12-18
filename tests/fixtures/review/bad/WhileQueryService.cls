// expect: APX-LOOP-SOQL
/** Planted defect: dynamic query in a while loop. */
public with sharing class WhileQueryService {
    /** @param n how many */
    public static void run(Integer n) {
        Integer i = 0;
        while (i < n) {
            Database.queryWithBinds('SELECT Id FROM Account', new Map<String, Object>(), AccessLevel.USER_MODE);
            i++;
        }
    }
}
