/**
 * Rates accounts Hot or Cold from their annual revenue.
 */
public with sharing class AccountRater {
    private static final Decimal HOT_FROM = 1000000;

    /**
     * Sets Rating on the given accounts and saves the ones that changed.
     * @param accounts accounts with Id, AnnualRevenue and Rating
     * @return how many accounts changed
     */
    public static Integer rate(List<Account> accounts) {
        List<Account> changed = new List<Account>();
        for (Account a : accounts) {
            String rating = (a.AnnualRevenue != null && a.AnnualRevenue > HOT_FROM) ? 'Hot' : 'Cold';
            if (isStrategic(a.Id)) {
                rating = 'Hot';
            }
            if (a.Rating != rating) {
                changed.add(new Account(Id = a.Id, Rating = rating));
            }
        }
        Database.update(changed, AccessLevel.USER_MODE);
        return changed.size();
    }

    /**
     * Strategic accounts are always Hot.
     * @param accountId the account
     * @return true when the account has an open strategic opportunity
     */
    private static Boolean isStrategic(Id accountId) {
        return [
            SELECT COUNT()
            FROM Opportunity
            WHERE AccountId = :accountId AND IsClosed = false AND Type = 'Strategic'
            WITH USER_MODE
        ] > 0;
    }
}
