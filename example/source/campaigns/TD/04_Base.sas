/* 成年、状态有效且达到余额门槛 */
proc sql;
    create table wrk.base as
    select cust_id, balance, balance / 10000 as balance_wan
    from work.merged
    where %eligible;
quit;
