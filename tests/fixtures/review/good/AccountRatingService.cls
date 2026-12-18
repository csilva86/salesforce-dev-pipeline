/**
 * Sets Account.Rating from annual revenue, in bulk and in user mode.
 */
public with sharing class AccountRatingService {
    /**
     * Rates the accounts with the given ids.
     * @param accountIds ids of the accounts to rate
     * @return the number of accounts updated
     */
    public static Integer rate(Set<Id> accountIds) {
        // for (Id i : accountIds) { [SELECT Id FROM Account] }  <- a comment, not code
        List<Account> accounts = [
            SELECT Id, AnnualRevenue, Rating
            FROM Account
            WHERE Id IN :accountIds
            WITH USER_MODE
        ];
        List<Account> changed = new List<Account>();
        for (Account a : accounts) {
            String rating = a.AnnualRevenue != null && a.AnnualRevenue >= 1000000 ? 'Hot' : 'Cold';
            if (a.Rating != rating) {
                a.Rating = rating;
                changed.add(a);
            }
        }
        if (!changed.isEmpty()) {
            Database.update(changed, AccessLevel.USER_MODE);
        }
        return changed.size();
    }
}
