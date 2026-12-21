/* 提取当月客户及主账户 */
data work.customer;
    set ods.customer_&month.;
run;
